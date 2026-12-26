import { useState } from 'react'
import { Check, Volume2 } from 'lucide-react'
import { useLanguage } from '../contexts/LanguageContext'
import { voiceProvider, VOICE_SPEEDS } from '../lib/voiceProvider'
import {
  assistantVoiceGender, assistantVoiceSpeed, saveVoicePreference,
  assistantName, voiceSampleText,
} from './SpeakReplyButton'

// اختيار صوت الرد وسرعته وتعليماته — في الإعدادات فقط، لا في
// المحادثة. الاختيار محفوظ على الجهاز ومع الحساب، فيعمل في
// الخلفية وعلى تليجرام أيضاً.
export default function VoiceSettings() {
  const { t } = useLanguage()
  const [gender, setGender] = useState(assistantVoiceGender)
  const [speed, setSpeed] = useState(assistantVoiceSpeed)
  const [name, setName] = useState(assistantName)

  const apply = (nextGender, nextSpeed, sample = true) => {
    setGender(nextGender)
    setSpeed(nextSpeed)
    saveVoicePreference(nextGender, nextSpeed)
    if (sample) {
      voiceProvider.prime()
      voiceProvider.speak(voiceSampleText(),
        { gender: nextGender, speed: nextSpeed })
    }
  }

  const optionClass = 'flex items-center gap-1 rounded-lg px-2.5 py-1.5 text-xs font-bold'
  const optionStyle = (active) => (active
    ? { background: 'var(--brand)', color: 'var(--brand-contrast)' }
    : { background: 'var(--surface-2)', color: 'var(--text-muted)' })

  return (
    <div>
      <h2 className="mb-1 flex items-center gap-2 font-bold text-ink">
        <Volume2 className="h-5 w-5 text-brand" /> {t('صوت الرد')}
      </h2>
      <div className="flex items-center gap-3 py-2.5 text-sm text-ink">
        <span className="flex-1">{t('صوت الرد')}</span>
        <div className="flex gap-1" role="group" aria-label={t('صوت الرد')}>
          {[{ value: 'female', label: 'امرأة' },
            { value: 'male', label: 'رجل' }].map((option) => (
            <button key={option.value} type="button"
              aria-pressed={gender === option.value}
              onClick={() => apply(option.value, speed)}
              className={optionClass}
              style={optionStyle(gender === option.value)}>
              {t(option.label)}
              {gender === option.value
                && <Check className="h-3 w-3" aria-hidden="true" />}
            </button>
          ))}
        </div>
      </div>
      <div className="flex items-center gap-3 py-2.5 text-sm text-ink">
        <span className="flex-1">{t('سرعة الصوت')}</span>
        <div className="flex gap-1" role="group" aria-label={t('سرعة الصوت')}>
          {VOICE_SPEEDS.map((value) => (
            <button key={value} type="button" dir="ltr"
              aria-pressed={speed === value}
              onClick={() => apply(gender, value)}
              className={optionClass}
              style={optionStyle(speed === value)}>
              x{value}
              {speed === value
                && <Check className="h-3 w-3" aria-hidden="true" />}
            </button>
          ))}
        </div>
      </div>
      <div className="flex items-center gap-3 py-2.5 text-sm text-ink">
        <span className="flex-1">{t('اسم المساعد')}</span>
        <input
          value={name}
          maxLength={30}
          placeholder={t('اختر اسماً لمساعدك')}
          aria-label={t('اسم المساعد')}
          onChange={(e) => setName(e.target.value)}
          onBlur={() => {
            saveVoicePreference(gender, speed, name)
            voiceProvider.prime()
            voiceProvider.speak(voiceSampleText(),
              { gender, speed })
          }}
          className="w-40 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-bold text-ink dark:border-slate-700 dark:bg-slate-900"
        />
      </div>
      <p className="pb-1 text-xs leading-5 text-ink-muted">
        {t('صوت الرد مسجل محفوظ في صحتي لامرأة ورجل وسرعته من x1 إلى x2، وعند تعذره يرجع صوت متصفحك؛ التعرف على الكلام قد يحتاج إنترنت ويعالجه متصفحك. يعمل في الخلفية وعلى تليجرام أيضاً، وسرعة تليجرام من مشغّل تليجرام نفسه. Chrome على أندرويد الأفضل، وSafari على آيفون محدود. الرد المنطوق مختصر، والتفاصيل كاملة نصاً في المحادثة.')}
      </p>
    </div>
  )
}
