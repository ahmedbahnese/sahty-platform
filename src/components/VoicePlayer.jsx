import { useEffect, useRef, useState } from 'react'
import { Pause, Play } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { voiceProvider } from '../lib/voiceProvider'

// مشغّل صغير مخصص للرسالة الصوتية المرسلة. مشغّل المتصفح الافتراضي
// بيفشل مع تسجيلات MediaRecorder (webm من غير مدة في البيانات الوصفية
// فتظهر مدة لا نهائية وزر التشغيل ما بيستجيبش على الموبايل) — هنا
// المدة معروفة من التسجيل نفسه، والتقدم بيتحسب منها، مع معالجة
// duration=Infinity بطلب النهاية مرة واحدة عند الحاجة.

function formatClock(totalSec) {
  const sec = Math.max(0, Math.floor(totalSec || 0))
  return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, '0')}`
}

export default function VoicePlayer({ src, durationSec = 0, className = '' }) {
  const { t } = useLanguage()
  const audioRef = useRef(null)
  const [playing, setPlaying] = useState(false)
  const [pos, setPos] = useState(0)
  const [knownDuration, setKnownDuration] = useState(durationSec || 0)
  const [failed, setFailed] = useState(false)

  useEffect(() => () => {
    try { audioRef.current?.pause() } catch { /* متوقف */ }
  }, [])

  useEffect(() => {
    setPlaying(false)
    setPos(0)
    setFailed(false)
    setKnownDuration(durationSec || 0)
  }, [src, durationSec])

  const duration = knownDuration > 0 ? knownDuration : 0
  const progress = duration > 0 ? Math.min(1, pos / duration) : 0

  const toggle = async () => {
    const audio = audioRef.current
    if (!audio) return
    if (playing) {
      audio.pause()
      return
    }
    setFailed(false)
    voiceProvider.claimExternalAudio(audio, {
      onInterrupted: () => setPlaying(false),
    })
    try {
      await audio.play()
    } catch {
      setFailed(true)
      setPlaying(false)
    }
  }

  const seek = (event) => {
    const audio = audioRef.current
    if (!audio || duration <= 0) return
    const rect = event.currentTarget.getBoundingClientRect()
    const ratio = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width))
    // في RTL الشريط بيتملى من اليمين بصرياً لكن النقر بيتحسب من الشمال،
    // فنعكس النسبة عشان مكان النقر يطابق مكان التقديم.
    const isRtl = document.documentElement.dir === 'rtl'
    const target = (isRtl ? 1 - ratio : ratio) * duration
    try {
      audio.currentTime = target
      setPos(target)
    } catch { /* تجاهل: بعض المتصفحات ترفض التقديم قبل التحميل */ }
  }

  return (
    <div className={`relative flex items-center gap-2 ${className}`} dir="ltr">
      <button
        type="button"
        onClick={toggle}
        aria-label={playing ? t('إيقاف مؤقت') : t('تشغيل التسجيل')}
        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-white/25 text-current transition hover:bg-white/40"
      >
        {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4 translate-x-[1px]" />}
      </button>
      <button
        type="button"
        onClick={seek}
        aria-label={t('التقديم في التسجيل')}
        className="relative h-6 min-w-[110px] flex-1 cursor-pointer"
      >
        <span className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-black/20" />
        <span
          className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-current opacity-80"
          style={{
            width: `${progress * 100}%`,
            ...(document.documentElement.dir === 'rtl' ? { right: 0 } : { left: 0 }),
          }}
        />
      </button>
      <span className="shrink-0 text-xs tabular-nums opacity-90">
        {formatClock(playing || pos > 0 ? pos : duration)}
      </span>
      {failed && (
        <span role="alert"
          className="absolute bottom-full start-0 z-50 mb-2 w-52 max-w-[80vw] rounded-2xl border border-amber-200 bg-amber-50 p-3 text-sm font-medium text-amber-800 shadow-xl dark:border-amber-900 dark:bg-amber-950 dark:text-amber-100">
          {t('تعذر تشغيل التسجيل')}
        </span>
      )}
      <audio
        ref={audioRef}
        src={src}
        preload="metadata"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => { setPlaying(false); setPos(0) }}
        onTimeUpdate={(e) => setPos(e.currentTarget.currentTime || 0)}
        onLoadedMetadata={(e) => {
          const d = e.currentTarget.duration
          if (Number.isFinite(d) && d > 0) {
            setKnownDuration((prev) => prev || d)
          } else if (!durationSec) {
            // webm من غير مدة: القفز لنهاية بعيدة يجبر المتصفح يحسبها.
            try { e.currentTarget.currentTime = Number.MAX_SAFE_INTEGER } catch { /* ignore */ }
          }
        }}
        onDurationChange={(e) => {
          const d = e.currentTarget.duration
          if (Number.isFinite(d) && d > 0) {
            setKnownDuration((prev) => prev || d)
            if (e.currentTarget.currentTime > d) {
              try { e.currentTarget.currentTime = 0 } catch { /* ignore */ }
            }
          }
        }}
        onError={() => { setFailed(true); setPlaying(false) }}
        className="hidden"
      />
    </div>
  )
}
