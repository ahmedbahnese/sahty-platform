import test from 'node:test'
import assert from 'node:assert/strict'
import {
  createWebSpeechVoiceProvider, pickVoice, splitSentences,
  spokenSummary, isBargeIn, countWords, cleanForSpeech,
  chunkForSpeech, voicePitch, voiceGenderHint,
} from '../src/lib/voiceProvider.js'

test('spoken summary: at most 3 points and 40 words, rest is details', () => {
  const long = Array.from({ length: 8 }, (_, i) =>
    `نقطة رقم ${i + 1} فيها كلمات كثيرة للشرح والتفصيل الزائد هنا الآن.`).join(' ')
  const { spoken, hasMore, wordCount } = spokenSummary(long)
  assert.ok(wordCount <= 40, `spoken words ${wordCount}`)
  assert.ok(splitSentences(spoken).length <= 3)
  assert.equal(hasMore, true)
  const short = spokenSummary('اشرب ماء وارتاح.')
  assert.equal(short.hasMore, false)
  assert.equal(short.spoken, 'اشرب ماء وارتاح.')
})

test('pickVoice prefers Egyptian Arabic and requested gender', () => {
  const voices = [
    { name: 'Microsoft Hamed', lang: 'ar-SA' },
    { name: 'Microsoft Salma', lang: 'ar-EG' },
    { name: 'English Voice', lang: 'en-US', default: true },
  ]
  assert.equal(pickVoice(voices, 'female').name, 'Microsoft Salma')
  assert.equal(pickVoice(voices, 'male').name, 'Microsoft Hamed')
  assert.equal(pickVoice([], 'female'), null)
})

test('barge-in ignores echo of the spoken sentence', () => {
  assert.equal(isBargeIn('اشرب ماء وارتاح', 'اشرب ماء وارتاح اليوم'), false)
  assert.equal(isBargeIn('استنى عندي سؤال تاني', 'اشرب ماء وارتاح'), true)
  assert.equal(isBargeIn('استنى', 'اشرب ماء'), false)
})

function fakeEnv() {
  const spoken = []
  class FakeRecognition {
    constructor() { fakeEnv.last = this }
    start() { this.started = true }
    stop() { this.stopped = true }
    abort() { this.aborted = true }
    emit(results, resultIndex = 0) {
      this.onresult({ resultIndex, results })
    }
  }
  class FakeUtterance {
    constructor(text) { this.text = text }
  }
  const synthesis = {
    cancelled: 0,
    getVoices: () => [{ name: 'Microsoft Salma', lang: 'ar-EG' }],
    speak(utterance) {
      spoken.push(utterance.text)
      utterance.onstart?.()
      // لا ننهي تلقائياً: الاختبار يتحكم في onend/المقاطعة.
      synthesis.current = utterance
    },
    cancel() { this.cancelled += 1 },
  }
  return {
    env: {
      SpeechRecognition: FakeRecognition,
      speechSynthesis: synthesis,
      SpeechSynthesisUtterance: FakeUtterance,
    },
    spoken, synthesis,
  }
}

const finalResult = (transcript) => {
  const result = [{ transcript }]
  result.isFinal = true
  return result
}
const interimResult = (transcript) => {
  const result = [{ transcript }]
  result.isFinal = false
  return result
}

test('listen: continuous, endpoint on final punctuation, stop is immediate', async () => {
  const { env } = fakeEnv()
  const provider = createWebSpeechVoiceProvider(env)
  const finals = []
  const controller = provider.listen({
    onFinal: (text, meta) => finals.push([text, meta]),
    silenceMs: 20,
  })
  const recognition = fakeEnv.last
  assert.equal(recognition.continuous, true)
  assert.equal(recognition.lang, 'ar-EG')
  recognition.emit([interimResult('عندي صداع')])
  recognition.emit([finalResult('عندي صداع من امبارح.')])
  assert.equal(finals.length, 1)
  assert.equal(finals[0][0], 'عندي صداع من امبارح.')
  assert.ok(finals[0][1].endpointLatencyMs >= 0)
  controller.stop()
  assert.equal(recognition.stopped, true)
})

test('listen: silence after final ends the sentence', async () => {
  const { env } = fakeEnv()
  const provider = createWebSpeechVoiceProvider(env)
  const finals = []
  provider.listen({ onFinal: (text) => finals.push(text), silenceMs: 15 })
  fakeEnv.last.emit([finalResult('أشعر بقلق')])
  await new Promise((resolve) => setTimeout(resolve, 40))
  assert.deepEqual(finals, ['أشعر بقلق'])
})

test('speak: short sentences read as one flowing chunk, interrupt cancels', () => {
  const { env, spoken, synthesis } = fakeEnv()
  const provider = createWebSpeechVoiceProvider(env)
  const sentences = []
  const long = `${'اشرب مية وارتاح في مكان هادي. '.repeat(8)}`
  const controller = provider.speak(long, {
    gender: 'female',
    onSentence: (sentence) => sentences.push(sentence),
  })
  assert.equal(spoken.length, 1, 'starts immediately with first chunk')
  assert.ok(spoken[0].length > 60, 'chunk merges sentences, no fragmentation')
  synthesis.current.onend()
  assert.equal(spoken.length, 2)
  const before = synthesis.cancelled
  controller.interrupt()
  assert.equal(synthesis.cancelled, before + 1)
  synthesis.current.onend()
  assert.equal(spoken.length, 2, 'no chunk after interrupt')
  assert.equal(sentences.length, 2)
})

test('gender beats dialect: woman never gets the male Egyptian voice', () => {
  const voices = [
    { name: 'Microsoft Shakir', lang: 'ar-EG' },
    { name: 'Microsoft Zariyah', lang: 'ar-SA' },
  ]
  assert.equal(pickVoice(voices, 'female').name, 'Microsoft Zariyah')
  assert.equal(pickVoice(voices, 'male').name, 'Microsoft Shakir')
  assert.equal(voiceGenderHint({ name: 'Samantha' }), 'female')
  assert.equal(voiceGenderHint({ name: 'Arabic' }), null)
})

test('single unknown Arabic voice still sounds distinct per choice', () => {
  const only = { name: 'Arabic', lang: 'ar-EG' }
  assert.ok(voicePitch(only, 'female') > 1.1)
  assert.ok(voicePitch(only, 'male') < 0.95)
  assert.equal(voicePitch({ name: 'Microsoft Salma' }, 'female'), 1)
  assert.ok(voicePitch({ name: 'Microsoft Shakir' }, 'female') > 1.2)
})

test('speech text strips emoji, markdown, symbols and links', () => {
  const clean = cleanForSpeech(
    '**أهلًا** 👋🌿 اشرب مية 💧 وارتاح ✅ شوف [التفاصيل](https://x.com/a) #صحتي ★ ٣٨°')
  assert.ok(!/[\u{1F000}-\u{1FAFF}\u{2600}-\u{27BF}*#\[\]]/u.test(clean), clean)
  assert.ok(!clean.includes('http'), clean)
  assert.ok(clean.includes('أهلًا') && clean.includes('التفاصيل'), clean)
  assert.ok(clean.includes('درجة'), clean)
  assert.deepEqual(chunkForSpeech('تمام 🌿. اشرب مية 💧. وارتاح.'),
    ['تمام. اشرب مية. وارتاح.'])
})

test('speak applies rate and gender pitch to the utterance', () => {
  const { env, synthesis } = fakeEnv()
  synthesis.getVoices = () => [{ name: 'Arabic', lang: 'ar-EG' }]
  const provider = createWebSpeechVoiceProvider(env)
  provider.speak('أهلًا بيك، أنا معاك.', { gender: 'female' })
  assert.equal(synthesis.current.rate, 1.05)
  assert.ok(synthesis.current.pitch > 1.1)
  provider.speak('أهلًا بيك، أنا معاك.', { gender: 'female', speed: 2 })
  assert.equal(synthesis.current.rate, 2.1)
  provider.speak('أهلًا بيك، أنا معاك.', { gender: 'male' })
  assert.ok(synthesis.current.pitch < 0.95)
})

test('unsupported browser reports clear fallback error', () => {
  const provider = createWebSpeechVoiceProvider({})
  assert.equal(provider.supported, false)
  let code = null
  provider.listen({ onError: (error) => { code = error } })
  assert.equal(code, 'unsupported')
})

test('word count helper', () => {
  assert.equal(countWords('واحد اثنين ثلاثة'), 3)
  assert.equal(countWords(''), 0)
})

test('speed badge cycle x1 -> x1.5 -> x2 -> x1', async () => {
  const { nextVoiceSpeed, normalizeVoiceSpeed, VOICE_SPEEDS } =
    await import('../src/lib/voiceProvider.js')
  assert.deepEqual(VOICE_SPEEDS, [1, 1.5, 2])
  assert.equal(nextVoiceSpeed(1), 1.5)
  assert.equal(nextVoiceSpeed(1.5), 2)
  assert.equal(nextVoiceSpeed(2), 1)
  assert.equal(normalizeVoiceSpeed(1.25), 1)
  assert.equal(normalizeVoiceSpeed('bad'), 1)
})

test('voice chat is one toggle button: press starts, press again stops, no box', async () => {
  const { readFile } = await import('node:fs/promises')
  const vc = await readFile(new URL('../src/components/VoiceConversation.jsx', import.meta.url), 'utf8')
  const floating = await readFile(new URL('../src/components/FloatingAIChat.jsx', import.meta.url), 'utf8')
  // نفس الزر يبدأ ويوقف
  assert.match(vc, /if \(active\) stopAll\(\); else start\(\)/)
  assert.match(vc, /onClick=\{toggle\} aria-pressed=\{active\}/)
  // مفيش مربع بدء/إيقاف ولا زر بدء منفصل
  assert.ok(!vc.includes('ابدأ محادثة صوتية'))
  assert.ok(!vc.includes('rounded-lg border'))
  // لا مربع ولا نصوص حالة: أيقونة الزر فقط
  for (const gone of ['بسمعك', 'بيجهز الرد', 'المساعد بيتكلم', 'كتم الصوت', 'عودة للكتابة', 'statusText', 'interim']) {
    assert.ok(!vc.includes(gone), gone)
  }
  assert.ok(!floating.includes('showVoiceChat'))
  assert.match(floating, /<VoiceConversation onSend=\{sendVoiceText\} accent="blue" compact \/>/)
})

test('long press opens autoplay + change-voice menu, short press toggles', async () => {
  const { readFile } = await import('node:fs/promises')
  const vc = await readFile(new URL('../src/components/VoiceConversation.jsx', import.meta.url), 'utf8')
  const btn = await readFile(new URL('../src/components/SpeakReplyButton.jsx', import.meta.url), 'utf8')
  // ضغطة مطولة 500ms تفتح القائمة وتمنع تشغيل/إيقاف المكالمة
  assert.match(vc, /setTimeout\(\(\) => \{[\s\S]*?longPressedRef\.current = true[\s\S]*?setMenu\('main'\)[\s\S]*?\}, 500\)/)
  assert.match(vc, /if \(longPressedRef\.current\) \{ longPressedRef\.current = false; return \}/)
  assert.match(vc, /onPointerDown=\{onPointerDown\}/)
  assert.match(vc, /onContextMenu=\{\(e\) => e\.preventDefault\(\)\}/)
  // خيارا القائمة الرئيسية
  assert.ok(vc.includes('تشغيل الرد تلقائيًا'))
  assert.ok(vc.includes('تغيير الصوت'))
  assert.match(vc, /role="menuitemcheckbox" aria-checked=\{autoplay\}/)
  // قائمة تغيير الصوت: رجل / امرأة / الإعدادات
  assert.match(vc, /value: 'male', label: 'رجل'/)
  assert.match(vc, /value: 'female', label: 'امرأة'/)
  assert.ok(vc.includes('to="/account-settings#preferences"'))
  assert.ok(vc.includes('الإعدادات'))
  // التفضيل محفوظ ويوقف النطق التلقائي عند إطفائه
  assert.ok(btn.includes("sahty-voice-autoplay"))
  assert.match(btn, /if \(pref === '0'\) return null/)
  assert.match(vc, /!assistantVoiceAutoplay\(\)/)
})


test('single audio lock: new voice interrupts previous, never two voices', () => {
  const { env, synthesis } = fakeEnv()
  const provider = createWebSpeechVoiceProvider(env)
  const interrupted = []
  provider.speak('الرد الأول طويل شوية.', {
    onInterrupted: () => interrupted.push('first'),
  })
  assert.equal(provider.isAudioActive(), true)
  const second = provider.speak('الرد الثاني.', {
    onInterrupted: () => interrupted.push('second'),
  })
  assert.deepEqual(interrupted, ['first'])
  assert.equal(synthesis.current.text, 'الرد الثاني.')
  // صوت خارجي (تسجيل/معاينة) يأخذ نفس القفل ويوقف الرد.
  const audio = {
    paused: false,
    pause() { this.paused = true },
    addEventListener() {},
  }
  provider.claimExternalAudio(audio, {
    onInterrupted: () => interrupted.push('external'),
  })
  assert.deepEqual(interrupted, ['first', 'second'])
  assert.equal(provider.isAudioActive(), true)
  // ورد جديد يوقف الصوت الخارجي.
  provider.speak('رد ثالث.')
  assert.equal(audio.paused, true)
  assert.deepEqual(interrupted, ['first', 'second', 'external'])
  second.interrupt() // قديم: لا يوقف الحالي
  assert.equal(provider.isAudioActive(), true)
  provider.stopAllAudio()
  assert.equal(provider.isAudioActive(), false)
})

test('single listen session: second surface stops the first', () => {
  const { env } = fakeEnv()
  const provider = createWebSpeechVoiceProvider(env)
  let interrupted = 0
  provider.listen({ onInterrupted: () => { interrupted += 1 } })
  const first = fakeEnv.last
  provider.listen({})
  assert.equal(interrupted, 1)
  assert.equal(first.stopped, true)
})

test('transcript never enters composer; errors are anchored popups', async () => {
  const { readFile } = await import('node:fs/promises')
  const read = (path) => readFile(new URL(path, import.meta.url), 'utf8')
  const [vc, recorder, symptom, speakBtn, player] = await Promise.all([
    read('../src/components/VoiceConversation.jsx'),
    read('../src/components/VoiceRecorder.jsx'),
    read('../src/pages/SymptomCheckerPage.jsx'),
    read('../src/components/SpeakReplyButton.jsx'),
    read('../src/components/VoicePlayer.jsx'),
  ])
  // فصل التركيز عن خانة الكتابة قبل الميكروفون
  assert.match(vc, /document\.activeElement\?\.blur/)
  assert.match(recorder, /document\.activeElement\?\.blur/)
  // فاحص الأعراض: بطاقة مستقلة ومتابعة كرسالة، لا ملء خانات
  assert.ok(symptom.includes('setVoiceSymptoms'))
  assert.ok(symptom.includes('sendFollowUp(text)'))
  assert.ok(!symptom.includes('setFollowUpInput(prev'))
  assert.ok(!/setSymptoms\(prev => prev\.map[\s\S]{0,120}text/.test(symptom))
  // أخطاء الصوت فقاعة فوق الزر لا نص يزحم خانة الكتابة
  for (const src of [vc, recorder, speakBtn, player]) {
    assert.match(src, /absolute bottom-full/)
    assert.match(src, /rounded-2xl[^"]*shadow-xl/)
  }
  // كل أسطح التشغيل تمر بالقفل الواحد
  assert.match(recorder, /claimExternalAudio/)
  assert.match(player, /claimExternalAudio/)
  assert.match(recorder, /stopAllAudio/)
})
