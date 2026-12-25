import test from 'node:test'
import assert from 'node:assert/strict'
import {
  createWebSpeechVoiceProvider, pickVoice, splitSentences,
  spokenSummary, isBargeIn, countWords,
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

test('speak: starts at first sentence, interrupt cancels immediately', () => {
  const { env, spoken, synthesis } = fakeEnv()
  const provider = createWebSpeechVoiceProvider(env)
  const sentences = []
  const controller = provider.speak('الجملة الأولى. الجملة الثانية؟ الثالثة!', {
    gender: 'female',
    onSentence: (sentence) => sentences.push(sentence),
  })
  assert.deepEqual(spoken, ['الجملة الأولى.'])
  synthesis.current.onend()
  assert.deepEqual(spoken, ['الجملة الأولى.', 'الجملة الثانية؟'])
  controller.interrupt()
  assert.equal(synthesis.cancelled, 1)
  synthesis.current.onend()
  assert.equal(spoken.length, 2, 'no sentence after interrupt')
  assert.equal(sentences.length, 2)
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
