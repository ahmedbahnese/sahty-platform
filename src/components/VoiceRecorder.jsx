import { useCallback, useEffect, useRef, useState } from 'react'
import { Mic, Pause, Play, Trash2, Send, X, AlertCircle } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { voiceProvider } from '../lib/voiceProvider'

// مسجّل صوتي على نمط واتساب: تسجيل فعلي بـ MediaRecorder، إيقاف مؤقت
// واستئناف أثناء التسجيل، ثم معاينة (تشغيل/إيقاف مؤقت/شريط تقدم) قبل
// إرسال صريح — مفيش إرسال تلقائي ومفيش فشل صامت: كل خطأ يظهر عربياً
// داخل المكوّن (رفض الميكروفون، عدم الدعم، فشل التسجيل) بدون alert.
//
// props:
//   onSend(blob, mimeType, durationSec) — يُنادى عند ضغط «إرسال» فقط.
//     أخطاء الرفع/الخادم مسؤولية الأب (يعرضها في المحادثة مع إعادة
//     محاولة)؛ المكوّن ينظّف نفسه بعد النداء مباشرة.
//   onCancel() اختياري — إلغاء/إغلاق المسجّل.
//   onError(message) اختياري — إشعار إضافي بجانب عرض الخطأ داخلياً.
//   disabled — تعطيل البدء/الإرسال (مثلاً أثناء انتظار رد الخادم).
//   compact — حجم أصغر للشات العائم.
//   autoStart — بدء التسجيل فور الظهور (ضغطة الميكروفون واحدة تكفي).

export const MAX_RECORDING_SEC = 120

const MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4']

function pickMimeType() {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') return ''
  for (const mime of MIME_CANDIDATES) {
    try {
      if (MediaRecorder.isTypeSupported(mime)) return mime
    } catch { /* جرّب التالي */ }
  }
  return '' // افتراضي المتصفح
}

function formatClock(totalSec) {
  const sec = Math.max(0, Math.floor(totalSec || 0))
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`
}

export default function VoiceRecorder({
  onSend,
  onCancel,
  onError,
  disabled = false,
  compact = false,
  autoStart = false,
}) {
  const { t } = useLanguage()
  // idle | recording | paused | preview
  const [phase, setPhase] = useState('idle')
  const [elapsed, setElapsed] = useState(0)
  const [wave, setWave] = useState([]) // تاريخ مستوى الصوت لرسم الموجة الحية
  const [error, setError] = useState(null)
  const [notice, setNotice] = useState(null)
  const [duration, setDuration] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [playPos, setPlayPos] = useState(0)

  const recorderRef = useRef(null)
  const streamRef = useRef(null)
  const chunksRef = useRef([])
  const blobRef = useRef(null)
  const previewUrlRef = useRef(null)
  const audioRef = useRef(null)
  const timerRef = useRef(null)
  const rafRef = useRef(null)
  const audioCtxRef = useRef(null)
  const analyserRef = useRef(null)
  const accumulatedMsRef = useRef(0) // مدة مسجلة بدون فترات الإيقاف المؤقت
  const segmentStartRef = useRef(0)
  const discardRef = useRef(false) // إلغاء أثناء التسجيل: لا نذهب للمعاينة
  const maxHitRef = useRef(false)
  const sendOnStopRef = useRef(false) // زر الإرسال أثناء التسجيل: إيقاف ثم إرسال فوراً
  const lastWaveRef = useRef(0)
  const pausedUrlRef = useRef(null)
  const mountedRef = useRef(true)

  const pauseSupported = typeof MediaRecorder !== 'undefined'
    && typeof MediaRecorder.prototype.pause === 'function'
    && typeof MediaRecorder.prototype.resume === 'function'

  const reportError = useCallback((message) => {
    if (mountedRef.current) setError(message)
    if (onError) onError(message)
  }, [onError])

  const stopLevelMeter = useCallback(() => {
    if (rafRef.current) cancelAnimationFrame(rafRef.current)
    rafRef.current = null
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {})
      audioCtxRef.current = null
    }
    analyserRef.current = null
  }, [])

  const stopStream = useCallback(() => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop())
      streamRef.current = null
    }
  }, [])

  const clearTimer = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current)
    timerRef.current = null
  }, [])

  const revokePreview = useCallback(() => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current)
      previewUrlRef.current = null
    }
    blobRef.current = null
  }, [])

  const resetToIdle = useCallback(() => {
    clearTimer()
    stopLevelMeter()
    stopStream()
    revokePreview()
    recorderRef.current = null
    chunksRef.current = []
    accumulatedMsRef.current = 0
    discardRef.current = false
    maxHitRef.current = false
    sendOnStopRef.current = false
    if (pausedUrlRef.current) { URL.revokeObjectURL(pausedUrlRef.current); pausedUrlRef.current = null }
    if (mountedRef.current) {
      setPhase('idle')
      setElapsed(0)
      setDuration(0)
      setPlaying(false)
      setPlayPos(0)
      setNotice(null)
      setWave([])
    }
  }, [clearTimer, stopLevelMeter, stopStream, revokePreview])

  const currentElapsedSec = useCallback(() => {
    const running = recorderRef.current?.state === 'recording'
      ? performance.now() - segmentStartRef.current
      : 0
    return (accumulatedMsRef.current + running) / 1000
  }, [])

  const finishRecording = useCallback(() => {
    const recorder = recorderRef.current
    if (!recorder || recorder.state === 'inactive') return
    if (recorder.state === 'recording') {
      accumulatedMsRef.current += performance.now() - segmentStartRef.current
    }
    clearTimer()
    try {
      recorder.stop() // onstop يبني المعاينة
    } catch {
      resetToIdle()
      reportError(t('حدث خطأ أثناء إيقاف التسجيل. حاول مرة أخرى.'))
    }
  }, [clearTimer, resetToIdle, reportError, t])

  const startLevelMeter = useCallback((stream) => {
    try {
      const AudioCtx = window.AudioContext || window.webkitAudioContext
      if (!AudioCtx) return
      const ctx = new AudioCtx()
      const source = ctx.createMediaStreamSource(stream)
      const analyser = ctx.createAnalyser()
      analyser.fftSize = 256
      source.connect(analyser)
      audioCtxRef.current = ctx
      analyserRef.current = analyser
      const data = new Uint8Array(analyser.fftSize)
      const tick = () => {
        if (!analyserRef.current) return
        analyserRef.current.getByteTimeDomainData(data)
        let sum = 0
        for (let i = 0; i < data.length; i += 1) {
          const v = (data[i] - 128) / 128
          sum += v * v
        }
        const rms = Math.sqrt(sum / data.length)
        const lvl = Math.min(1, rms * 3.5)
        if (mountedRef.current) {
          const now = performance.now()
          if (now - lastWaveRef.current > 120) {
            lastWaveRef.current = now
            setWave((prev) => [...prev.slice(-47), lvl])
          }
        }
        rafRef.current = requestAnimationFrame(tick)
      }
      rafRef.current = requestAnimationFrame(tick)
    } catch {
      // مؤشر المستوى تجميلي — فشله لا يوقف التسجيل
    }
  }, [])

  const startRecording = useCallback(async () => {
    if (disabled) return
    // لا صوت آخر أثناء التسجيل، والمنطوق لا يدخل خانة الكتابة.
    voiceProvider.stopAllAudio()
    try { document.activeElement?.blur?.() } catch { /* اختياري */ }
    setError(null)
    setNotice(null)
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      reportError(t('متصفحك لا يدعم التسجيل الصوتي. جرّب متصفحاً حديثاً مثل كروم أو سفاري المحدّث، أو اكتب سؤالك نصاً.'))
      return
    }
    let stream
    try {
      try {
        // جودة أوضح للتفريغ: كسب تلقائي وقناة واحدة ومعدل عيّنة عالٍ
        // حيث يدعم الجهاز، مع رجوع لقيود أبسط لو رفضها المتصفح.
        stream = await navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
            channelCount: 1,
            sampleRate: 48000,
          },
        })
      } catch (constraintErr) {
        if (constraintErr?.name !== 'OverconstrainedError') throw constraintErr
        stream = await navigator.mediaDevices.getUserMedia({
          audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
        })
      }
    } catch (err) {
      if (err?.name === 'NotAllowedError' || err?.name === 'SecurityError') {
        reportError(t('تم رفض إذن الميكروفون. اسمح باستخدام الميكروفون من إعدادات المتصفح ثم حاول مرة أخرى.'))
      } else if (err?.name === 'NotFoundError' || err?.name === 'OverconstrainedError') {
        reportError(t('لم يتم العثور على ميكروفون على هذا الجهاز.'))
      } else if (err?.name === 'NotReadableError') {
        reportError(t('الميكروفون مشغول أو غير متاح حالياً — أغلق أي تطبيق آخر يستخدمه وحاول مرة أخرى.'))
      } else {
        reportError(t('تعذر بدء التسجيل. تأكد من إذن الميكروفون وحاول مرة أخرى.'))
      }
      return
    }
    if (!mountedRef.current) {
      stream.getTracks().forEach((track) => track.stop())
      return
    }

    revokePreview()
    streamRef.current = stream
    chunksRef.current = []
    accumulatedMsRef.current = 0
    discardRef.current = false
    maxHitRef.current = false

    const mimeType = pickMimeType()
    let recorder
    try {
      const recorderOptions = { audioBitsPerSecond: 128000 }
      if (mimeType) recorderOptions.mimeType = mimeType
      recorder = new MediaRecorder(stream, recorderOptions)
    } catch {
      try {
        recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
      } catch {
        stopStream()
        reportError(t('تعذر بدء التسجيل في هذا المتصفح. جرّب متصفحاً حديثاً أو اكتب سؤالك نصاً.'))
        return
      }
    }
    recorderRef.current = recorder

    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) chunksRef.current.push(event.data)
    }
    recorder.onerror = () => {
      discardRef.current = true
      resetToIdle()
      reportError(t('حدث خطأ أثناء التسجيل. حاول مرة أخرى.'))
    }
    recorder.onstop = () => {
      stopLevelMeter()
      stopStream()
      clearTimer()
      const recordedSec = accumulatedMsRef.current / 1000
      if (discardRef.current) {
        resetToIdle()
        return
      }
      const type = recorder.mimeType || mimeType || 'audio/webm'
      const blob = new Blob(chunksRef.current, { type })
      chunksRef.current = []
      recorderRef.current = null
      if (!blob.size || recordedSec < 0.5) {
        resetToIdle()
        reportError(t('التسجيل قصير جداً — سجّل رسالة أطول ثم أرسلها.'))
        return
      }
      if (sendOnStopRef.current) {
        sendOnStopRef.current = false
        recorderRef.current = null
        try { onSend(blob, type, recordedSec) } catch { /* الأب يعرض الخطأ */ }
        resetToIdle()
        return
      }
      blobRef.current = blob
      previewUrlRef.current = URL.createObjectURL(blob)
      if (!mountedRef.current) return
      setDuration(recordedSec)
      setElapsed(recordedSec)
      setPlayPos(0)
      setPlaying(false)
      setPhase('preview')
      if (maxHitRef.current) {
        setNotice(t('وصلت للحد الأقصى للتسجيل (دقيقتان) — اسمع التسجيل ثم أرسله.'))
      }
    }

    try {
      recorder.start(250)
    } catch {
      stopStream()
      recorderRef.current = null
      reportError(t('تعذر بدء التسجيل. حاول مرة أخرى.'))
      return
    }
    segmentStartRef.current = performance.now()
    setElapsed(0)
    setPhase('recording')
    startLevelMeter(stream)

    clearTimer()
    timerRef.current = setInterval(() => {
      const sec = currentElapsedSec()
      if (mountedRef.current) setElapsed(sec)
      if (sec >= MAX_RECORDING_SEC && recorderRef.current?.state !== 'inactive') {
        maxHitRef.current = true
        finishRecording()
      }
    }, 200)
  }, [disabled, reportError, revokePreview, resetToIdle, stopLevelMeter, stopStream, clearTimer, startLevelMeter, currentElapsedSec, finishRecording, onSend, t])

  const pauseRecording = () => {
    const recorder = recorderRef.current
    if (!recorder || recorder.state !== 'recording') return
    if (!pauseSupported) {
      setNotice(t('الإيقاف المؤقت غير مدعوم في متصفحك — يمكنك إيقاف التسجيل وسماعه قبل الإرسال.'))
      return
    }
    try {
      recorder.pause()
      accumulatedMsRef.current += performance.now() - segmentStartRef.current
      setElapsed(accumulatedMsRef.current / 1000)
      setPhase('paused')
    } catch {
      setNotice(t('الإيقاف المؤقت غير مدعوم في متصفحك — يمكنك إيقاف التسجيل وسماعه قبل الإرسال.'))
    }
  }

  const resumeRecording = () => {
    const recorder = recorderRef.current
    if (!recorder || recorder.state !== 'paused') return
    if (audioRef.current) audioRef.current.pause()
    setPlaying(false)
    setPlayPos(0)
    if (pausedUrlRef.current) { URL.revokeObjectURL(pausedUrlRef.current); pausedUrlRef.current = null }
    try {
      recorder.resume()
      segmentStartRef.current = performance.now()
      setNotice(null)
      setPhase('recording')
    } catch {
      reportError(t('تعذر استئناف التسجيل — أوقف التسجيل واسمعه قبل الإرسال.'))
    }
  }

  const cancelRecording = () => {
    discardRef.current = true
    const recorder = recorderRef.current
    if (recorder && recorder.state !== 'inactive') {
      try { recorder.stop() } catch { resetToIdle() }
    } else {
      resetToIdle()
    }
    setError(null)
    if (onCancel) onCancel()
  }

  const deletePreview = () => {
    if (audioRef.current) audioRef.current.pause()
    resetToIdle()
    setError(null)
    if (onCancel) onCancel()
  }

  // إرسال مباشر من حالة التسجيل/الإيقاف المؤقت (زي واتساب)
  const finishAndSend = () => {
    if (disabled) return
    if (audioRef.current) audioRef.current.pause()
    sendOnStopRef.current = true
    finishRecording()
  }

  // سماع ما سُجّل حتى الآن أثناء الإيقاف المؤقت من غير إنهاء التسجيل
  const togglePausedListen = () => {
    const audio = audioRef.current
    if (!audio) return
    if (playing) { audio.pause(); setPlaying(false); return }
    if (!pausedUrlRef.current) {
      const type = recorderRef.current?.mimeType || 'audio/webm'
      const blob = new Blob(chunksRef.current, { type })
      if (!blob.size) return
      pausedUrlRef.current = URL.createObjectURL(blob)
      audio.src = pausedUrlRef.current
    }
    if (playPos >= elapsed - 0.05) audio.currentTime = 0
    voiceProvider.claimExternalAudio(audio, {
      onInterrupted: () => setPlaying(false),
    })
    audio.play().then(() => setPlaying(true)).catch(() => {
      setNotice(t('تعذر سماع التسجيل الآن — يمكنك استئنافه أو إرساله.'))
    })
  }

  const handleSend = () => {
    const blob = blobRef.current
    if (!blob || disabled) return
    if (audioRef.current) audioRef.current.pause()
    const mimeType = blob.type || 'audio/webm'
    const durationSec = duration
    try {
      onSend(blob, mimeType, durationSec)
    } catch {
      reportError(t('فشل إرسال التسجيل — حاول مرة أخرى.'))
      return
    }
    resetToIdle()
    setError(null)
  }

  const togglePlay = () => {
    const audio = audioRef.current
    if (!audio) return
    if (playing) {
      audio.pause()
      setPlaying(false)
    } else {
      if (playPos >= duration - 0.05) audio.currentTime = 0
      voiceProvider.claimExternalAudio(audio, {
        onInterrupted: () => setPlaying(false),
      })
      audio.play().then(() => setPlaying(true)).catch(() => {
        reportError(t('تعذر تشغيل التسجيل للمعاينة — يمكنك إرساله أو إعادة تسجيله.'))
      })
    }
  }

  const seek = (event) => {
    const audio = audioRef.current
    if (!audio || !duration) return
    const rect = event.currentTarget.getBoundingClientRect()
    const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width))
    const target = ratio * duration
    try { audio.currentTime = target } catch { /* بعض صيغ webm تقاوم التقديم */ }
    setPlayPos(target)
  }

  // بدء تلقائي عند الظهور لو طلب الأب ذلك
  const autoStartedRef = useRef(false)
  useEffect(() => {
    if (autoStart && !autoStartedRef.current) {
      autoStartedRef.current = true
      startRecording()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoStart])

  // تنظيف كامل عند الإزالة: إيقاف الميكروفون والمؤقتات والروابط
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      discardRef.current = true
      clearTimer()
      stopLevelMeter()
      const recorder = recorderRef.current
      if (recorder && recorder.state !== 'inactive') {
        try { recorder.stop() } catch { /* ignore */ }
      }
      stopStream()
      try { audioRef.current?.pause() } catch { /* متوقف */ }
      revokePreview()
    }
  }, [clearTimer, stopLevelMeter, stopStream, revokePreview])

  // شريط صغير بسيط على نمط واتساب: مؤقّت، موجة، حذف، إيقاف/استئناف، إرسال
  const progress = duration > 0 ? Math.min(1, playPos / duration) : 0
  const pausedProgress = elapsed > 0 ? Math.min(1, playPos / elapsed) : 0
  const bars = Array.from({ length: 40 }, (_, i) => {
    const v = wave[wave.length - 40 + i]
    return v == null ? 0.12 : Math.max(0.12, v)
  })
  const renderWave = (ratio, onSeek) => (
    <div
      dir="ltr"
      role={onSeek ? 'slider' : undefined}
      aria-label={onSeek ? t('تقدم التشغيل') : undefined}
      onClick={onSeek || undefined}
      className={`flex h-9 min-w-0 flex-1 items-center gap-[2px] overflow-hidden ${onSeek ? 'cursor-pointer' : ''}`}
      aria-hidden={!onSeek}
    >
      {bars.map((v, i) => (
        <span
          key={i}
          className={`w-[3px] shrink-0 rounded-full ${ratio != null && i / bars.length <= ratio ? 'bg-blue-600' : 'bg-gray-300'}`}
          style={{ height: `${4 + v * 24}px` }}
        />
      ))}
    </div>
  )
  const iconBtn = 'inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full transition-colors disabled:opacity-40'
  const sendBtn = (
    <button
      type="button"
      onClick={phase === 'preview' ? handleSend : finishAndSend}
      disabled={disabled}
      className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-blue-600 text-white shadow-sm transition-colors hover:bg-blue-700 disabled:opacity-40"
      aria-label={t('إرسال')}
      title={t('إرسال')}
    >
      <Send className="h-5 w-5" />
    </button>
  )
  const trashBtn = (onClick) => (
    <button
      type="button"
      onClick={onClick}
      className={`${iconBtn} text-gray-500 hover:bg-red-50 hover:text-red-600`}
      aria-label={t('حذف')}
      title={t('حذف')}
    >
      <Trash2 className="h-5 w-5" />
    </button>
  )
  const timer = (sec) => (
    <span dir="ltr" className="w-11 shrink-0 text-center text-sm font-medium tabular-nums text-gray-700">
      {formatClock(sec)}
    </span>
  )

  return (
    <div dir="rtl" className="relative">
      {(error || notice) && (
        <div role={error ? 'alert' : 'status'}
          className="absolute bottom-full start-0 z-50 mb-2 flex w-72 max-w-[85vw] items-start gap-2 rounded-2xl border border-amber-200 bg-amber-50 p-3 text-sm font-medium text-amber-800 shadow-xl dark:border-amber-900 dark:bg-amber-950 dark:text-amber-100">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="flex-1">{error || notice}</span>
          <button type="button" aria-label={t('إغلاق')}
            onClick={() => { setError(null); setNotice(null) }}
            className="shrink-0 rounded-full p-0.5 hover:bg-amber-100 dark:hover:bg-amber-900">
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>
      )}

      <div dir="ltr" className={`flex items-center gap-1 rounded-full border border-gray-200 bg-white px-2 shadow-sm ${compact ? 'h-12' : 'h-14'}`}>
        {phase === 'idle' && (
          <>
            <button
              type="button"
              onClick={startRecording}
              disabled={disabled}
              className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-red-600 text-white transition-colors hover:bg-red-700 disabled:opacity-40"
              aria-label={t('تسجيل رسالة صوتية')}
              title={t('تسجيل رسالة صوتية')}
            >
              <Mic className="h-5 w-5" />
            </button>
            <span dir="rtl" className="min-w-0 flex-1 truncate px-1 text-sm text-gray-500">
              {t('اضغط للتسجيل، واسمع رسالتك قبل إرسالها (حتى دقيقتين).')}
            </span>
            {onCancel && (
              <button type="button" onClick={onCancel} className={`${iconBtn} text-gray-500 hover:bg-gray-100`} aria-label={t('إغلاق')}>
                <X className="h-5 w-5" />
              </button>
            )}
          </>
        )}

        {phase === 'recording' && (
          <>
            {timer(elapsed)}
            {renderWave(null, null)}
            {trashBtn(cancelRecording)}
            <button
              type="button"
              onClick={pauseSupported ? pauseRecording : finishRecording}
              className={`${iconBtn} border-2 border-red-500 text-red-500 hover:bg-red-50`}
              aria-label={t('إيقاف مؤقت')}
              title={t('إيقاف مؤقت')}
            >
              <Pause className="h-5 w-5" />
            </button>
            {sendBtn}
          </>
        )}

        {phase === 'paused' && (
          <>
            {timer(elapsed)}
            {renderWave(pausedProgress, null)}
            {trashBtn(cancelRecording)}
            <button
              type="button"
              onClick={togglePausedListen}
              className={`${iconBtn} bg-gray-100 text-gray-700 hover:bg-gray-200`}
              aria-label={playing ? t('إيقاف مؤقت') : t('تشغيل')}
              title={playing ? t('إيقاف مؤقت') : t('تشغيل')}
            >
              {playing ? <Pause className="h-5 w-5" /> : <Play className="h-5 w-5" />}
            </button>
            <button
              type="button"
              onClick={resumeRecording}
              className={`${iconBtn} border-2 border-blue-600 text-blue-600 hover:bg-blue-50`}
              aria-label={t('استئناف التسجيل')}
              title={t('استئناف التسجيل')}
            >
              <Mic className="h-5 w-5" />
            </button>
            {sendBtn}
            <audio
              ref={audioRef}
              preload="metadata"
              onTimeUpdate={(e) => setPlayPos(Math.min(e.currentTarget.currentTime, elapsed))}
              onEnded={() => { setPlaying(false); setPlayPos(elapsed) }}
              onPause={() => setPlaying(false)}
              className="hidden"
            />
          </>
        )}

        {phase === 'preview' && (
          <>
            {timer(playing || playPos > 0 ? playPos : duration)}
            {renderWave(progress, seek)}
            {trashBtn(deletePreview)}
            <button
              type="button"
              onClick={togglePlay}
              className={`${iconBtn} border-2 border-blue-600 text-blue-600 hover:bg-blue-50`}
              aria-label={playing ? t('إيقاف مؤقت') : t('تشغيل')}
              title={playing ? t('إيقاف مؤقت') : t('تشغيل')}
            >
              {playing ? <Pause className="h-5 w-5" /> : <Play className="h-5 w-5" />}
            </button>
            {sendBtn}
            <audio
              ref={audioRef}
              src={previewUrlRef.current || undefined}
              preload="metadata"
              onTimeUpdate={(e) => setPlayPos(Math.min(e.currentTarget.currentTime, duration))}
              onEnded={() => { setPlaying(false); setPlayPos(duration) }}
              onPause={() => setPlaying(false)}
              className="hidden"
            />
          </>
        )}
      </div>
    </div>
  )
}
