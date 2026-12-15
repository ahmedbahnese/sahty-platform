import { useCallback, useEffect, useRef, useState } from 'react'
import { Mic, Pause, Play, Square, Trash2, RotateCcw, Send, X, AlertCircle } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'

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
  const [level, setLevel] = useState(0)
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
    if (mountedRef.current) setLevel(0)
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
    if (mountedRef.current) {
      setPhase('idle')
      setElapsed(0)
      setDuration(0)
      setPlaying(false)
      setPlayPos(0)
      setNotice(null)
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
        if (mountedRef.current) setLevel(Math.min(1, rms * 3.5))
        rafRef.current = requestAnimationFrame(tick)
      }
      rafRef.current = requestAnimationFrame(tick)
    } catch {
      // مؤشر المستوى تجميلي — فشله لا يوقف التسجيل
    }
  }, [])

  const startRecording = useCallback(async () => {
    if (disabled) return
    setError(null)
    setNotice(null)
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      reportError(t('متصفحك لا يدعم التسجيل الصوتي. جرّب متصفحاً حديثاً مثل كروم أو سفاري المحدّث، أو اكتب سؤالك نصاً.'))
      return
    }
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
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
      recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
    } catch {
      try {
        recorder = new MediaRecorder(stream)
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
  }, [disabled, reportError, revokePreview, resetToIdle, stopLevelMeter, stopStream, clearTimer, startLevelMeter, currentElapsedSec, finishRecording, t])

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
      setLevel(0)
      setPhase('paused')
    } catch {
      setNotice(t('الإيقاف المؤقت غير مدعوم في متصفحك — يمكنك إيقاف التسجيل وسماعه قبل الإرسال.'))
    }
  }

  const resumeRecording = () => {
    const recorder = recorderRef.current
    if (!recorder || recorder.state !== 'paused') return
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
  }

  const rerecord = () => {
    if (audioRef.current) audioRef.current.pause()
    resetToIdle()
    startRecording()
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
      revokePreview()
    }
  }, [clearTimer, stopLevelMeter, stopStream, revokePreview])

  const btnBase = `inline-flex items-center justify-center gap-1.5 rounded-xl font-semibold transition-colors disabled:opacity-40 ${compact ? 'min-h-[40px] px-3 text-sm' : 'min-h-[48px] px-4 text-sm'}`
  const progress = duration > 0 ? Math.min(100, (playPos / duration) * 100) : 0

  return (
    <div dir="rtl" className={`rounded-2xl border border-gray-200 bg-white ${compact ? 'p-3' : 'p-4'}`}>
      {error && (
        <div className="mb-3 flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span className="flex-1">{error}</span>
          <button type="button" onClick={() => setError(null)} className="shrink-0 text-red-400 hover:text-red-600" aria-label={t('إغلاق')}>
            <X className="h-4 w-4" />
          </button>
        </div>
      )}
      {notice && !error && (
        <div className="mb-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-800" role="status">
          {notice}
        </div>
      )}

      {phase === 'idle' && (
        <div className="flex items-center gap-3">
          <button
            type="button"
            onClick={startRecording}
            disabled={disabled}
            className={`${btnBase} bg-red-600 text-white hover:bg-red-700`}
          >
            <Mic className="h-5 w-5" />
            {t('تسجيل رسالة صوتية')}
          </button>
          <p className="text-xs text-gray-500">
            {t('اضغط للتسجيل، واسمع رسالتك قبل إرسالها (حتى دقيقتين).')}
          </p>
          {onCancel && (
            <button type="button" onClick={onCancel} className={`${btnBase} ms-auto bg-gray-100 text-gray-600 hover:bg-gray-200`} aria-label={t('إغلاق')}>
              <X className="h-4 w-4" />
            </button>
          )}
        </div>
      )}

      {(phase === 'recording' || phase === 'paused') && (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <span className={`h-3 w-3 shrink-0 rounded-full bg-red-600 ${phase === 'recording' ? 'animate-pulse' : 'opacity-40'}`} />
            <span className="text-sm font-semibold text-gray-800">
              {phase === 'recording' ? t('جاري التسجيل...') : t('التسجيل متوقف مؤقتاً')}
            </span>
            <span dir="ltr" className="text-sm tabular-nums text-gray-600">
              {formatClock(elapsed)} / {formatClock(MAX_RECORDING_SEC)}
            </span>
            {/* مؤشر مستوى الصوت */}
            <div dir="ltr" className="ms-auto flex items-end gap-[3px]" aria-hidden="true">
              {Array.from({ length: 12 }).map((_, i) => (
                <span
                  key={i}
                  className={`w-[3px] rounded-full transition-all ${phase === 'recording' && level * 12 > i ? 'bg-red-500' : 'bg-gray-200'}`}
                  style={{ height: `${6 + i * 1.4}px` }}
                />
              ))}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {phase === 'recording' && pauseSupported && (
              <button type="button" onClick={pauseRecording} className={`${btnBase} bg-amber-100 text-amber-800 hover:bg-amber-200`}>
                <Pause className="h-5 w-5" />
                {t('إيقاف مؤقت')}
              </button>
            )}
            {phase === 'paused' && (
              <button type="button" onClick={resumeRecording} className={`${btnBase} bg-emerald-600 text-white hover:bg-emerald-700`}>
                <Play className="h-5 w-5" />
                {t('استئناف التسجيل')}
              </button>
            )}
            <button type="button" onClick={finishRecording} className={`${btnBase} bg-blue-600 text-white hover:bg-blue-700`}>
              <Square className="h-4 w-4" />
              {t('إيقاف وسماع')}
            </button>
            <button type="button" onClick={cancelRecording} className={`${btnBase} bg-gray-100 text-gray-600 hover:bg-red-50 hover:text-red-600`}>
              <Trash2 className="h-4 w-4" />
              {t('إلغاء')}
            </button>
          </div>
        </div>
      )}

      {phase === 'preview' && (
        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={togglePlay}
              className={`inline-flex shrink-0 items-center justify-center rounded-full bg-blue-600 text-white transition-colors hover:bg-blue-700 ${compact ? 'h-11 w-11' : 'h-12 w-12'}`}
              aria-label={playing ? t('إيقاف مؤقت') : t('تشغيل')}
            >
              {playing ? <Pause className="h-5 w-5" /> : <Play className="h-5 w-5" />}
            </button>
            <div className="min-w-0 flex-1">
              <div
                dir="ltr"
                role="slider"
                aria-label={t('تقدم التشغيل')}
                aria-valuemin={0}
                aria-valuemax={Math.round(duration)}
                aria-valuenow={Math.round(playPos)}
                onClick={seek}
                className="h-2.5 w-full cursor-pointer rounded-full bg-gray-200"
              >
                <div className="h-full rounded-full bg-blue-600 transition-[width] duration-150" style={{ width: `${progress}%` }} />
              </div>
              <div dir="ltr" className="mt-1 flex justify-between text-xs tabular-nums text-gray-500">
                <span>{formatClock(playPos)}</span>
                <span>{formatClock(duration)}</span>
              </div>
            </div>
          </div>
          <audio
            ref={audioRef}
            src={previewUrlRef.current || undefined}
            preload="metadata"
            onTimeUpdate={(e) => setPlayPos(Math.min(e.currentTarget.currentTime, duration))}
            onEnded={() => { setPlaying(false); setPlayPos(duration) }}
            onPause={() => setPlaying(false)}
            className="hidden"
          />
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={handleSend} disabled={disabled} className={`${btnBase} bg-blue-600 text-white hover:bg-blue-700`}>
              <Send className="h-4 w-4" />
              {t('إرسال')}
            </button>
            <button type="button" onClick={rerecord} disabled={disabled} className={`${btnBase} bg-gray-100 text-gray-700 hover:bg-gray-200`}>
              <RotateCcw className="h-4 w-4" />
              {t('إعادة التسجيل')}
            </button>
            <button type="button" onClick={deletePreview} className={`${btnBase} bg-gray-100 text-gray-600 hover:bg-red-50 hover:text-red-600`}>
              <Trash2 className="h-4 w-4" />
              {t('حذف')}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}
