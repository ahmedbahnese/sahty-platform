// طبقة الصوت الوحيدة في صحتي (مرحلة 3) — واجهتان فقط:
//   provider.listen(...)  كلام المستخدم -> نص (speech-to-text)
//   provider.speak(...)   نص الرد -> صوت (text-to-speech)
// التنفيذ مجاني بالكامل: نطق الرد بصوت مسجل محفوظ في صحتي
// (امرأة/رجل مميزان فعلياً عبر Groq Orpheus على خطته المجانية،
// كاش خاص قصير بلا رابط عام)، وعند أي فشل صوت المتصفح بديلاً.
// الاستماع Web Speech API. لا مزوّد مدفوع.
//
// حدود صادقة: التعرف على الكلام في أغلب المتصفحات (Chrome خاصة)
// يعالج الصوت عبر الإنترنت عند مزوّد المتصفح، فلا ضمان بلا
// إنترنت. صحتي لا تخزّن أي تسجيل صوتي خام — النص المفرّغ فقط،
// وبحفظ اختياري بموافقة المستخدم. Chrome على أندرويد هو الأفضل
// دعماً؛ Safari على آيفون محدود (قد لا يتوفر التعرف أصلاً).

// أسماء أصوات عربية معروفة في Microsoft/Apple/Google — النوع
// يُستنتج من الاسم فقط، والمطابقة بكلمة كاملة حتى لا يطابق
// «man» داخل «woman» أو «Samantha».
const FEMALE_HINTS = [
  'female', 'woman', 'salma', 'hoda', 'amira', 'laila', 'layla',
  'mariam', 'maryam', 'noura', 'sara', 'zira', 'samantha', 'zariyah',
  'amina', 'fatima', 'amal', 'mouna', 'reem', 'rana', 'sana', 'amany',
  'iman', 'aysha', 'yasmin', 'huda', 'nour', 'dina', 'rasha', 'hala',
]
const MALE_HINTS = [
  'male', 'man', 'hamed', 'shakir', 'tarek', 'omar', 'youssef',
  'david', 'daniel', 'majed', 'maged', 'naayf', 'hamdan', 'moaz',
  'fahed', 'rami', 'jamal', 'hedi', 'bassel', 'taim', 'laith',
  'saleh', 'abdullah', 'ali', 'kareem', 'ahmed', 'khalid', 'yusuf',
]

export function voiceGenderHint(voice) {
  const words = String(voice?.name || voice?.voiceURI || '')
    .toLowerCase().split(/[^a-z]+/).filter(Boolean)
  if (words.some((word) => FEMALE_HINTS.includes(word))) return 'female'
  if (words.some((word) => MALE_HINTS.includes(word))) return 'male'
  return null
}

/**
 * اختيار صوت الجهاز: النوع المطلوب أولاً ثم اللهجة المصرية.
 * قبل كده كانت اللهجة ترجّح صوت رجل مصري على صوت امرأة عربي،
 * فاختيار «امرأة» كان يطلع رجل. الصوت المخالف للنوع يُستبعد
 * عملياً ما دام فيه بديل مطابق.
 */
export function pickVoice(voices = [], gender = 'female') {
  const arabic = voices.filter((v) => /^ar([-_]|$)/i.test(v.lang || ''))
  const pool = arabic.length ? arabic : voices
  if (!pool.length) return null
  const score = (voice) => {
    let points = 0
    const hint = voiceGenderHint(voice)
    if (hint === gender) points += 8
    else if (hint) points -= 8
    if (/^ar[-_]eg/i.test(voice.lang || '')) points += 3
    else if (/^ar/i.test(voice.lang || '')) points += 2
    if (voice.default) points += 0.5
    return points
  }
  return [...pool].sort((a, b) => score(b) - score(a))[0]
}

/**
 * أجهزة كتير فيها صوت عربي واحد بس بلا نوع معروف (Android غالباً)،
 * فاختيار امرأة/رجل كان بيطلع نفس الصوت. درجة الصوت تفرّق
 * الاختيارين فعلياً لما مفيش صوت مطابق للنوع على الجهاز.
 */
export function voicePitch(voice, gender = 'female') {
  const hint = voiceGenderHint(voice)
  if (hint === gender) return 1
  if (gender === 'female') return hint === 'male' ? 1.3 : 1.18
  return hint === 'female' ? 0.78 : 0.88
}

/**
 * تنظيف النص قبل النطق: الإيموجي والرموز والماركداون والروابط
 * لا تُقرأ أبداً — كان الصوت ينطق أسماء الإيموجي والنجوم.
 * تبقى الحروف والأرقام وعلامات الوقف الطبيعية بس.
 */
export function cleanForSpeech(text) {
  return String(text || '')
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/https?:\/\/\S+|www\.\S+/gi, ' ')
    // eslint-disable-next-line no-misleading-character-class
    .replace(/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}\u{2190}-\u{21FF}\u{2B00}-\u{2BFF}\u{FE0F}\u{200D}\u{20E3}]/gu, ' ')
    .replace(/[#*_`>~|\\]/g, ' ')
    .replace(/°/g, ' درجة ')
    .replace(/%/g, ' في المية ')
    .replace(/&/g, ' و ')
    .replace(/\s*[-–—•·▪◦►]\s*/g, '، ')
    .replace(/(^|\s)د\.\s+/g, '$1دكتور ')
    .replace(/\s+/g, ' ')
    .replace(/\s+([.،؟!؛:])/g, '$1')
    .replace(/([،؛:])\s*([.؟!])/g, '$2')
    .trim()
}

/** تقسيم الرد لجمل مكتملة بعد التنظيف — بلا تقطيع عند الفاصلة المنقوطة. */
export function splitSentences(text) {
  const clean = cleanForSpeech(text)
  if (!clean) return []
  const guarded = clean.replace(/(\d)\.(\d)/g, '$1<dot>$2')
  const parts = guarded.match(/[^.!؟?]+[.!؟?]?/g) || [guarded]
  return parts
    .map((part) => part.replace(/<dot>/g, '.').trim())
    .filter((part) => /[\p{L}\p{N}]/u.test(part))
}

/**
 * تجميع الجمل في مقاطع نطق واحدة متصلة (حتى ~180 حرفاً):
 * النطق جملة-جملة كان بيوقف بين كل جملة والتانية فيبان متقطع
 * وبطيء. المقطع الواحد يقرأ بإيقاع طبيعي متصل، والحد يمنع
 * تجمّد Chrome مع المقاطع الطويلة جداً.
 */
export function chunkForSpeech(text, maxChars = 180) {
  const chunks = []
  let current = ''
  const push = () => { if (current.trim()) chunks.push(current.trim()); current = '' }
  for (const sentence of splitSentences(text)) {
    const pieces = sentence.length > maxChars
      ? sentence.split(/(?<=،)\s+/) : [sentence]
    for (const piece of pieces) {
      if (current && current.length + piece.length + 1 > maxChars) push()
      current = current ? `${current} ${piece}` : piece
      if (current.length >= maxChars) push()
    }
  }
  push()
  return chunks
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

export const VOICE_SPEEDS = [1, 1.5, 2]
export function clampVoiceSpeed(speed) {
  const value = Number(speed)
  if (!Number.isFinite(value)) return 1
  return Math.min(2, Math.max(1, value))
}
/** أقرب سرعة من دورة الشارة x1 ثم x1.5 ثم x2. */
export function normalizeVoiceSpeed(speed) {
  const value = clampVoiceSpeed(speed)
  return VOICE_SPEEDS.reduce((best, option) => (
    Math.abs(option - value) < Math.abs(best - value) ? option : best), 1)
}
/** ضغطة الشارة: x1 -> x1.5 -> x2 -> x1. */
export function nextVoiceSpeed(speed) {
  const current = normalizeVoiceSpeed(speed)
  const index = VOICE_SPEEDS.indexOf(current)
  return VOICE_SPEEDS[(index + 1) % VOICE_SPEEDS.length]
}

export function createWebSpeechVoiceProvider(env = globalThis) {
  const Recognition = env.SpeechRecognition || env.webkitSpeechRecognition
  const synthesis = env.speechSynthesis || null
  const savedAudioCache = new Map()
  const savedVoiceNames = new Map()
  // قفل صوت واحد لكل الأسطح: أي صوت جديد يوقف السابق فوراً،
  // سواء رداً منطوقاً أو تسجيلاً أو معاينة — ممنوع صوتان معاً.
  let activeSpeech = null
  let activeListener = null
  let activeExternalAudio = null
  const claimSpeech = (controller) => {
    if (activeExternalAudio) {
      const external = activeExternalAudio
      activeExternalAudio = null
      try { external.audio.pause() } catch { /* متوقف */ }
      external.onInterrupted?.()
    }
    if (activeSpeech && activeSpeech !== controller) {
      const previous = activeSpeech
      activeSpeech = null
      previous.interrupt()
    }
    activeSpeech = controller
  }
  const releaseSpeech = (controller) => {
    if (activeSpeech === controller) activeSpeech = null
  }

  return {
    supported: Boolean(Recognition),
    canSpeak: Boolean(synthesis) || (typeof env.fetch === 'function' && typeof env.Audio === 'function'),

    /** هل فيه صوت شغال/موقوف مؤقتاً يملك القفل الآن؟ */
    isAudioActive() {
      return Boolean(activeSpeech || activeExternalAudio)
    },

    /** إيقاف كل صوت فوراً (رد منطوق/تسجيل/معاينة). */
    stopAllAudio() {
      if (activeExternalAudio) {
        const external = activeExternalAudio
        activeExternalAudio = null
        try { external.audio.pause() } catch { /* متوقف */ }
        external.onInterrupted?.()
      }
      if (activeSpeech) {
        const current = activeSpeech
        activeSpeech = null
        current.interrupt()
      }
      try { synthesis?.cancel() } catch { /* لا صوت */ }
    },

    /**
     * تسجيل عنصر صوت خارجي (رسالة/معاينة) في نفس القفل:
     * يوقف أي رد منطوق أو صوت آخر قبل تشغيله.
     */
    claimExternalAudio(audio, { onInterrupted } = {}) {
      if (!audio) return () => {}
      if (activeSpeech) {
        const current = activeSpeech
        activeSpeech = null
        current.interrupt()
      }
      if (activeExternalAudio && activeExternalAudio.audio !== audio) {
        const previous = activeExternalAudio
        activeExternalAudio = null
        try { previous.audio.pause() } catch { /* متوقف */ }
        previous.onInterrupted?.()
      }
      const entry = { audio, onInterrupted }
      activeExternalAudio = entry
      const release = () => {
        if (activeExternalAudio === entry) activeExternalAudio = null
      }
      audio.addEventListener?.('pause', release, { once: true })
      audio.addEventListener?.('ended', release, { once: true })
      return release
    },

    /**
     * تجهيز النطق داخل ضغطة المستخدم نفسها: Safari/Chrome على
     * الهاتف يمنعان speechSynthesis لو بدأ بعد انتظار الشبكة،
     * فكان الرد يظهر نصاً بلا صوت. نطق صامت قصير عند الضغط
     * يفتح الباب لنطق الرد لاحقاً.
     */
    prime() {
      if (!synthesis || activeSpeech || activeExternalAudio) return false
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
    listen({ onInterim, onFinal, onError, onInterrupted, silenceMs = 1400 } = {}) {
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
      const controller = {
        stop() {
          if (stopped) return
          stopped = true
          if (activeListener === controller) activeListener = null
          clearTimeout(silenceTimer)
          try { recognition.stop() } catch { /* متوقف أصلاً */ }
          try { recognition.abort?.() } catch { /* اختياري */ }
        },
      }
      // جلسة استماع واحدة فقط في الصفحة كلها (عائم/صفحة/نفسية).
      if (activeListener && activeListener !== controller) {
        const previous = activeListener
        activeListener = null
        previous.stop()
        previous.onInterrupted?.()
      }
      controller.onInterrupted = onInterrupted
      activeListener = controller
      try {
        recognition.start()
      } catch {
        controller.stop()
        onError?.('service-not-allowed')
      }
      return controller
    },

    /**
     * نطق جملة-جملة: يبدأ بأول جملة مكتملة فوراً.
     * يرجع متحكماً { interrupt } يوقف الصوت في نفس اللحظة.
     */
    speakBrowser(text, { gender = 'female', speed: initialSpeed = 1, volume = 1, onSentence, onDone, onError, onInterrupted, _claim = true } = {}) {
      let speed = initialSpeed
      const sentences = chunkForSpeech(text)
      if (!synthesis || !sentences.length) {
        if (sentences.length && _claim) {
          claimSpeech({ interrupt() { onInterrupted?.() } })
          activeSpeech = null
        }
        if (!synthesis && sentences.length) onError?.('synthesis-unsupported')
        onDone?.()
        return { interrupt() {}, pause() {}, resume() {}, setSpeed() {} }
      }
      let interrupted = false
      let finished = false
      let index = 0
      const startedAt = Date.now()
      let voice = pickVoice(synthesis.getVoices?.() || [], gender)
      const controller = {
        interrupt() {
          if (interrupted || finished) return
          interrupted = true
          releaseSpeech(controller)
          try { synthesis.cancel() } catch { /* لا صوت أصلاً */ }
          onInterrupted?.()
        },
        pause() {
          if (!interrupted && !finished) {
            try { synthesis.pause() } catch { /* اختياري */ }
          }
        },
        resume() {
          if (!interrupted && !finished
              && (!_claim || activeSpeech === controller)) {
            try { synthesis.resume() } catch { /* اختياري */ }
          }
        },
        setSpeed(next) { speed = clampVoiceSpeed(next) },
      }
      if (_claim) claimSpeech(controller)

      const speakNext = () => {
        if (interrupted) return
        if (index >= sentences.length) {
          finished = true
          releaseSpeech(controller)
          onDone?.()
          return
        }
        const sentence = sentences[index]
        index += 1
        // الأصوات قد تصل متأخرة (Chrome): أعد الاختيار كل مقطع
        // حتى لا نعلق على صوت افتراضي وصل قبل الصوت المطلوب.
        voice = pickVoice(synthesis.getVoices?.() || [], gender) || voice
        const utterance = new env.SpeechSynthesisUtterance(sentence)
        utterance.lang = voice?.lang || 'ar-EG'
        if (voice) utterance.voice = voice
        // إيقاع مصري طبيعي: أسرع قليلاً من الافتراضي البطيء،
        // ودرجة صوت تفرّق امرأة/رجل لو الجهاز بصوت واحد.
        utterance.rate = Math.min(2.1, 1.05 * clampVoiceSpeed(speed))
        utterance.pitch = voicePitch(voice, gender)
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
      // أصوات الجهاز قد تصل متأخرة في Chrome: لو لسه مفيش صوت
      // عربي، استنى لحظة قصيرة لوصول القائمة الكاملة قبل النطق
      // بصوت افتراضي غلط النوع.
      const hasArabic = (synthesis.getVoices?.() || [])
        .some((v) => /^ar([-_]|$)/i.test(v.lang || ''))
      // امسح أي نطق قديم عالق في الطابور حتى لا يتداخل أو يؤخر.
      try { synthesis.cancel() } catch { /* لا صوت أصلاً */ }
      if (!hasArabic && typeof synthesis.addEventListener === 'function') {
        let waited = false
        const begin = () => { if (!waited && !interrupted) { waited = true; speakNext() } }
        synthesis.addEventListener('voiceschanged', begin, { once: true })
        setTimeout(begin, 500)
      } else {
        speakNext()
      }
      return controller
    },

    /**
     * صوت مسجل محفوظ أولاً (امرأة/رجل حقيقيان، سرعة x1-x2 بلا
     * تغيير درجة الصوت)، وكاش جلسة خاص في الذاكرة. أي فشل
     * (شبكة/حد مجاني/منع تشغيل) يرجع لصوت المتصفح فوراً.
     */
    speak(text, options = {}) {
      const { gender = 'female', speed: initialSpeed = 1, volume = 1,
        onSentence, onDone, onError, onInterrupted } = options
      let speed = initialSpeed
      const clean = cleanForSpeech(text)
      const canSaved = typeof env.fetch === 'function'
        && typeof env.Audio === 'function'
        && typeof env.URL?.createObjectURL === 'function' && clean
      if (!canSaved) return this.speakBrowser(text, options)
      let interrupted = false
      let finished = false
      let fallbackStarted = false
      let audio = null
      let fallback = null
      const abort = typeof env.AbortController === 'function'
        ? new env.AbortController() : null
      const startedAt = Date.now()
      const finish = () => {
        if (interrupted || finished) return
        finished = true
        releaseSpeech(controller)
        onDone?.()
      }
      const runFallback = () => {
        if (interrupted || finished || fallbackStarted) return
        fallbackStarted = true
        try { audio?.pause() } catch { /* متوقف */ }
        fallback = this.speakBrowser(text, {
          ...options, speed, _claim: false,
          onDone: finish,
          onError: (code) => {
            if (interrupted || finished) return
            finished = true
            releaseSpeech(controller)
            onError?.(code)
          },
          onInterrupted: undefined,
        })
      }
      const controller = {
        interrupt() {
          if (interrupted || finished) return
          interrupted = true
          releaseSpeech(controller)
          abort?.abort()
          try { audio?.pause() } catch { /* متوقف */ }
          fallback?.interrupt()
          try { synthesis?.cancel() } catch { /* لا صوت */ }
          onInterrupted?.()
        },
        pause() {
          if (interrupted || finished) return
          try { audio?.pause() } catch { /* متوقف */ }
          fallback?.pause?.()
        },
        resume() {
          if (interrupted || finished || activeSpeech !== controller) return
          try { audio?.play() } catch { /* اختياري */ }
          fallback?.resume?.()
        },
        setSpeed(next) {
          speed = clampVoiceSpeed(next)
          if (audio) audio.playbackRate = speed
            * (audio.preservesPitch === false ? 0.86 : 1)
          fallback?.setSpeed?.(speed)
        },
      }
      claimSpeech(controller)
      ;(async () => {
        try {
          const cacheKey = `${gender}|${clean}`
          let url = savedAudioCache.get(cacheKey)
          let savedVoiceName = savedVoiceNames.get(cacheKey) || ''
          if (!url) {
            const token = env.localStorage?.getItem?.('token')
            const response = await env.fetch('/api/ai/tts', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json',
                ...(token ? { Authorization: `Bearer ${token}` } : {}) },
              body: JSON.stringify({ text: clean, gender }),
              signal: abort?.signal,
            })
            if (!response.ok) throw new Error('tts-unavailable')
            const serverVoice = response.headers?.get?.('X-Saheaty-Voice') || ''
            const blob = await response.blob()
            if (!blob?.size) throw new Error('tts-empty')
            url = env.URL.createObjectURL(blob)
            savedVoiceName = serverVoice
            savedVoiceNames.set(cacheKey, serverVoice)
            savedAudioCache.set(cacheKey, url)
            while (savedAudioCache.size > 20) {
              const [oldKey, oldUrl] = savedAudioCache.entries().next().value
              savedAudioCache.delete(oldKey)
              env.URL.revokeObjectURL?.(oldUrl)
            }
          }
          if (interrupted) return
          audio = new env.Audio(url)
          // صوت Google العربي واحد (امرأة): للرجل درجة أخفض فعلياً.
          const malePitch = gender === 'male'
            && savedVoiceName.startsWith('google-ar')
          audio.playbackRate = clampVoiceSpeed(speed)
            * (malePitch ? 0.86 : 1)
          audio.preservesPitch = !malePitch
          audio.volume = Math.min(1, Math.max(0, volume))
          audio.onended = finish
          audio.onerror = runFallback
          await audio.play()
          // تشغيل في الخلفية: جلسة وسائط النظام تبقي الصوت ظاهراً
          // وقابلاً للإيقاف من شاشة القفل/الإشعارات حيث يدعم الجهاز.
          try {
            if (env.navigator?.mediaSession && env.MediaMetadata) {
              env.navigator.mediaSession.metadata = new env.MediaMetadata(
                { title: 'صحتي — رد المساعد', artist: 'صحتي' })
              env.navigator.mediaSession.setActionHandler?.('pause',
                () => audio?.pause())
              env.navigator.mediaSession.setActionHandler?.('play',
                () => audio?.play())
            }
          } catch { /* اختياري */ }
          if (!interrupted) {
            onSentence?.(clean, { voiceName: gender === 'male'
              ? 'saved-male' : 'saved-female',
              startLatencyMs: Date.now() - startedAt })
          }
        } catch {
          if (!interrupted) runFallback()
        }
      })()
      return controller
    },
  }
}

// المثيل الافتراضي الذي يستخدمه المساعدان — استبداله هنا فقط يكفي.
export const voiceProvider = createWebSpeechVoiceProvider()
