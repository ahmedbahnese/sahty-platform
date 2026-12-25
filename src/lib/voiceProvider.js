// طبقة الصوت الوحيدة في صحتي (مرحلة 3) — واجهتان فقط:
//   provider.listen(...)  كلام المستخدم -> نص (speech-to-text)
//   provider.speak(...)   نص الرد -> صوت (text-to-speech)
// التنفيذ الحالي مجاني بالكامل: Web Speech API في المتصفح
// (SpeechRecognition + speechSynthesis)، بلا أي مزوّد مدفوع وبلا
// خادم صوت. استبدال الطبقة لاحقاً بمزوّد آخر لا يغيّر المساعدين:
// يكفي تنفيذ listen/speak بنفس العقد.
//
// حدود صادقة: التعرف على الكلام في أغلب المتصفحات (Chrome خاصة)
// يعالج الصوت عبر الإنترنت عند مزوّد المتصفح، فلا ضمان بلا
// إنترنت. صحتي لا تخزّن أي تسجيل صوتي خام — النص المفرّغ فقط،
// وبحفظ اختياري بموافقة المستخدم. Chrome على أندرويد هو الأفضل
// دعماً؛ Safari على آيفون محدود (قد لا يتوفر التعرف أصلاً).

const FEMALE_HINTS = [
  'female', 'woman', 'salma', 'hoda', 'amira', 'laila', 'layla',
  'mariam', 'noura', 'sara', 'zira', 'samantha', 'google عربي',
  'microsoft salma', 'microsoft hoda',
]
const MALE_HINTS = [
  'male', 'man', 'hamed', 'shakir', 'tarek', 'omar', 'youssef',
  'david', 'daniel', 'microsoft hamed', 'microsoft shakir',
]

export function voiceGenderHint(voice) {
  const name = String(voice?.name || '').toLowerCase()
  if (FEMALE_HINTS.some((hint) => name.includes(hint))) return 'female'
  if (MALE_HINTS.some((hint) => name.includes(hint))) return 'male'
  return null
}

/** اختيار صوت الجهاز: عربي مصري أولاً، ثم عربي، مع تفضيل النوع. */
export function pickVoice(voices = [], gender = 'female') {
  const arabic = voices.filter((v) => /^ar([-_]|$)/i.test(v.lang || ''))
  const pool = arabic.length ? arabic : voices
  if (!pool.length) return null
  const score = (voice) => {
    let points = 0
    if (/^ar[-_]eg/i.test(voice.lang || '')) points += 4
    else if (/^ar/i.test(voice.lang || '')) points += 2
    if (voiceGenderHint(voice) === gender) points += 3
    if (voice.default) points += 1
    return points
  }
  return [...pool].sort((a, b) => score(b) - score(a))[0]
}

/** تقسيم الرد لجمل مكتملة — النطق يبدأ من أول جملة فوراً. */
export function splitSentences(text) {
  const clean = String(text || '')
    .replace(/[*_`#>]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
  if (!clean) return []
  const parts = clean.match(/[^.!؟?؛;\n]+[.!؟?؛;]?/g) || [clean]
  return parts.map((part) => part.trim()).filter(Boolean)
}

export function countWords(text) {
  return String(text || '').trim().split(/\s+/).filter(Boolean).length
}

/**
 * ما يُنطق صوتياً: أهم 3 نقاط/جمل، بحد أقصى 40 كلمة.
 * الباقي يبقى نصاً ويعرضه زر «التفاصيل» في الواجهة.
 */
export function spokenSummary(text, { maxWords = 40, maxPoints = 3 } = {}) {
  const sentences = splitSentences(text)
  const picked = []
  let words = 0
  for (const sentence of sentences) {
    if (picked.length >= maxPoints) break
    const sentenceWords = countWords(sentence)
    if (picked.length && words + sentenceWords > maxWords) break
    if (!picked.length && sentenceWords > maxWords) {
      picked.push(`${sentence.split(/\s+/).slice(0, maxWords).join(' ')}…`)
      words = maxWords
      break
    }
    picked.push(sentence)
    words += sentenceWords
  }
  const spoken = picked.join(' ')
  return {
    spoken,
    hasMore: countWords(text) > countWords(spoken.replace(/…$/, '')),
    wordCount: countWords(spoken),
  }
}

const normalizeWords = (text) => String(text || '')
  .toLowerCase()
  .replace(/[ً-ٰٟ]/g, '')
  .replace(/[^\p{L}\p{N}\s]/gu, ' ')
  .split(/\s+/)
  .filter(Boolean)

/**
 * مقاطعة حقيقية أم صدى صوت المساعد نفسه؟ أثناء النطق قد يلتقط
 * الميكروفون صوت الجهاز؛ لا نعدّها مقاطعة إلا بكلمتين على الأقل
 * ليستا من الجملة المنطوقة حالياً.
 */
export function isBargeIn(transcript, spokenNow) {
  const heard = normalizeWords(transcript)
  if (heard.length < 2) return false
  const spoken = new Set(normalizeWords(spokenNow))
  const fresh = heard.filter((word) => !spoken.has(word))
  return fresh.length >= 2
}

export const VOICE_ERROR_MESSAGES = {
  'not-allowed': 'الميكروفون غير مسموح به. اسمح بالميكروفون من إعدادات المتصفح، أو اكتب رسالتك نصاً.',
  'service-not-allowed': 'خدمة التعرف على الكلام غير متاحة في هذا المتصفح. اكتب رسالتك نصاً، أو جرّب Chrome.',
  'audio-capture': 'لا يوجد ميكروفون متاح. اكتب رسالتك نصاً.',
  network: 'التعرف على الكلام يحتاج إنترنت في هذا المتصفح ولم يصل للخدمة. تأكد من الاتصال أو اكتب نصاً.',
  'no-speech': 'لم أسمع كلاماً واضحاً. قرّب الميكروفون وحاول مرة أخرى، أو اكتب نصاً.',
  unsupported: 'المحادثة الصوتية غير مدعومة في هذا المتصفح. Chrome على أندرويد هو الأفضل، ودعم Safari على آيفون محدود. اكتب رسالتك نصاً.',
  aborted: '',
}

export function createWebSpeechVoiceProvider(env = globalThis) {
  const Recognition = env.SpeechRecognition || env.webkitSpeechRecognition
  const synthesis = env.speechSynthesis || null

  return {
    supported: Boolean(Recognition),
    canSpeak: Boolean(synthesis),

    /**
     * تجهيز النطق داخل ضغطة المستخدم نفسها: Safari/Chrome على
     * الهاتف يمنعان speechSynthesis لو بدأ بعد انتظار الشبكة،
     * فكان الرد يظهر نصاً بلا صوت. نطق صامت قصير عند الضغط
     * يفتح الباب لنطق الرد لاحقاً.
     */
    prime() {
      if (!synthesis) return false
      try {
        synthesis.resume?.()
        const utterance = new env.SpeechSynthesisUtterance('.')
        utterance.volume = 0
        utterance.rate = 10
        utterance.lang = 'ar-EG'
        synthesis.speak(utterance)
        return true
      } catch {
        return false
      }
    },

    /**
     * استماع مستمر مع كشف نهاية الجملة: نتيجة نهائية + صمت قصير
     * (أو علامة ترقيم ختامية) => onFinal مرة واحدة لكل جملة.
     * يرجع متحكماً { stop } — إيقاف فوري بلا انتظار.
     */
    listen({ onInterim, onFinal, onError, silenceMs = 1400 } = {}) {
      if (!Recognition) {
        onError?.('unsupported')
        return { stop() {} }
      }
      const recognition = new Recognition()
      recognition.lang = 'ar-EG'
      recognition.continuous = true
      recognition.interimResults = true
      recognition.maxAlternatives = 1
      let stopped = false
      let finalBuffer = ''
      let silenceTimer = null
      let lastSpeechAt = 0

      const flush = () => {
        const text = finalBuffer.trim()
        finalBuffer = ''
        if (text && !stopped) {
          onFinal?.(text, {
            // تأخير تقريبي من آخر صوت مسموع حتى إعلان نهاية الجملة.
            endpointLatencyMs: lastSpeechAt
              ? Math.max(0, Date.now() - lastSpeechAt) : null,
          })
        }
      }
      const armSilence = () => {
        clearTimeout(silenceTimer)
        silenceTimer = setTimeout(flush, silenceMs)
      }

      recognition.onresult = (event) => {
        let interim = ''
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const result = event.results[i]
          const transcript = result[0]?.transcript || ''
          if (result.isFinal) finalBuffer += ` ${transcript}`
          else interim += transcript
        }
        lastSpeechAt = Date.now()
        if (interim.trim()) onInterim?.((finalBuffer + interim).trim())
        if (/[.!؟?]\s*$/.test(finalBuffer.trim()) && !interim.trim()) {
          clearTimeout(silenceTimer)
          flush()
        } else if (finalBuffer.trim() || interim.trim()) {
          armSilence()
        }
      }
      recognition.onerror = (event) => {
        if (stopped) return
        // no-speech أثناء انتظار طبيعي: إعادة تشغيل صامتة مرة،
        // وغيره خطأ واضح يحوّل الواجهة للكتابة.
        if (event.error === 'no-speech') {
          try { recognition.start() } catch { onError?.('no-speech') }
          return
        }
        if (event.error !== 'aborted') onError?.(event.error || 'network')
      }
      recognition.onend = () => {
        // continuous قد ينتهي من نفسه (خاصة Safari): أكمل الاستماع
        // ما لم يوقفنا المستخدم صراحة.
        if (!stopped) {
          try { recognition.start() } catch { /* onError سيتولى */ }
        }
      }
      try {
        recognition.start()
      } catch {
        onError?.('service-not-allowed')
      }
      return {
        stop() {
          stopped = true
          clearTimeout(silenceTimer)
          try { recognition.stop() } catch { /* متوقف أصلاً */ }
          try { recognition.abort?.() } catch { /* اختياري */ }
        },
      }
    },

    /**
     * نطق جملة-جملة: يبدأ بأول جملة مكتملة فوراً.
     * يرجع متحكماً { interrupt } يوقف الصوت في نفس اللحظة.
     */
    speak(text, { gender = 'female', volume = 1, onSentence, onDone, onError } = {}) {
      const sentences = splitSentences(text)
      if (!synthesis || !sentences.length) {
        if (!synthesis && sentences.length) onError?.('synthesis-unsupported')
        onDone?.()
        return { interrupt() {} }
      }
      let interrupted = false
      let index = 0
      const startedAt = Date.now()
      let voice = pickVoice(synthesis.getVoices?.() || [], gender)

      const speakNext = () => {
        if (interrupted) return
        if (index >= sentences.length) {
          onDone?.()
          return
        }
        const sentence = sentences[index]
        index += 1
        // الأصوات قد تصل متأخرة: أعد الاختيار قبل أول جملة.
        if (!voice) voice = pickVoice(synthesis.getVoices?.() || [], gender)
        const utterance = new env.SpeechSynthesisUtterance(sentence)
        utterance.lang = voice?.lang || 'ar-EG'
        if (voice) utterance.voice = voice
        utterance.rate = 1
        utterance.volume = Math.min(1, Math.max(0, volume))
        // Chrome قد يترك المحرك paused بعد مقاطعة سابقة فيصمت الرد.
        try { synthesis.resume?.() } catch { /* اختياري */ }
        utterance.onstart = () => onSentence?.(sentence, {
          voiceName: voice?.name || null,
          voiceLang: voice?.lang || null,
          startLatencyMs: Date.now() - startedAt,
        })
        utterance.onend = speakNext
        utterance.onerror = (event) => {
          if (interrupted || event.error === 'canceled'
              || event.error === 'interrupted') return
          onError?.(event.error || 'synthesis-failed')
          speakNext()
        }
        synthesis.speak(utterance)
      }
      // أصوات الجهاز قد تصل متأخرة في Chrome — لا ننتظرها طويلاً.
      if (!(synthesis.getVoices?.() || []).length
          && typeof synthesis.addEventListener === 'function') {
        let waited = false
        const begin = () => { if (!waited) { waited = true; speakNext() } }
        synthesis.addEventListener('voiceschanged', begin, { once: true })
        setTimeout(begin, 300)
      } else {
        speakNext()
      }
      return {
        interrupt() {
          interrupted = true
          try { synthesis.cancel() } catch { /* لا صوت أصلاً */ }
        },
      }
    },
  }
}

// المثيل الافتراضي الذي يستخدمه المساعدان — استبداله هنا فقط يكفي.
export const voiceProvider = createWebSpeechVoiceProvider()
