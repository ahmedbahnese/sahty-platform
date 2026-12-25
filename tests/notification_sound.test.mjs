import test from 'node:test'
import assert from 'node:assert/strict'
import {
  categoryForNotification, loadNotificationSoundSettings,
  normalizeNotificationSoundSettings, saveNotificationSoundSettings,
  shouldPlayNotificationSound, tonesForCategory,
} from '../src/lib/notificationSound.js'
import { createWebSpeechVoiceProvider } from '../src/lib/voiceProvider.js'

test('sound settings: defaults on, volume clamped, per-type off respected', () => {
  const defaults = normalizeNotificationSoundSettings(null)
  assert.equal(defaults.enabled, true)
  assert.equal(defaults.volume, 70)
  assert.equal(shouldPlayNotificationSound('medication', defaults), true)

  const custom = normalizeNotificationSoundSettings({
    enabled: true, volume: 250, types: { medication: false },
  })
  assert.equal(custom.volume, 100)
  assert.equal(shouldPlayNotificationSound('medication', custom), false)
  assert.equal(shouldPlayNotificationSound('appointment', custom), true)

  const off = normalizeNotificationSoundSettings({ enabled: false, volume: 80 })
  assert.equal(shouldPlayNotificationSound('system', off), false)
  const silent = normalizeNotificationSoundSettings({ enabled: true, volume: 0 })
  assert.equal(shouldPlayNotificationSound('system', silent), false)
})

test('sound settings persist to storage and reload', () => {
  const store = new Map()
  const storage = {
    getItem: (k) => store.get(k) ?? null,
    setItem: (k, v) => store.set(k, v),
  }
  saveNotificationSoundSettings(
    { enabled: true, volume: 35, types: { rating: false } }, storage)
  const loaded = loadNotificationSoundSettings(storage)
  assert.equal(loaded.volume, 35)
  assert.equal(loaded.types.rating, false)
  assert.equal(loaded.types.medication, true)
})

test('every notification type maps to a sound category with its own tone', () => {
  assert.equal(categoryForNotification({ type: 'medication' }), 'medication')
  assert.equal(categoryForNotification(
    { type: 'system', reference_type: 'medication_reminder:1:due' }), 'medication')
  assert.equal(categoryForNotification({ type: 'appointment' }), 'appointment')
  assert.equal(categoryForNotification({ type: 'pharmacy_order' }), 'orders')
  assert.equal(categoryForNotification({ type: 'nursing_request' }), 'orders')
  assert.equal(categoryForNotification(
    { type: 'system', reference_type: 'rating_reminder:lab:3' }), 'rating')
  assert.equal(categoryForNotification({ type: 'emergency' }), 'emergency')
  assert.equal(categoryForNotification({ type: 'blood_bank' }), 'emergency')
  assert.equal(categoryForNotification({ type: 'announcement' }), 'system')
  assert.equal(categoryForNotification({}), 'system')
  const tones = ['medication', 'appointment', 'orders', 'rating', 'emergency', 'system']
    .map((c) => JSON.stringify(tonesForCategory(c)))
  assert.equal(new Set(tones).size, tones.length, 'distinct tone per category')
})

test('voice prime speaks silently inside the user gesture', () => {
  const spoken = []
  class FakeUtterance { constructor(text) { this.text = text } }
  const provider = createWebSpeechVoiceProvider({
    speechSynthesis: {
      getVoices: () => [],
      speak: (u) => spoken.push(u),
      cancel() {},
      resume() { this.resumed = true },
    },
    SpeechSynthesisUtterance: FakeUtterance,
  })
  assert.equal(provider.canSpeak, true)
  assert.equal(provider.prime(), true)
  assert.equal(spoken.length, 1)
  assert.equal(spoken[0].volume, 0)
})

test('speak reports unsupported synthesis instead of silent text-only', () => {
  const provider = createWebSpeechVoiceProvider({})
  assert.equal(provider.canSpeak, false)
  let code = null
  provider.speak('اشرب ماء وارتاح.', { onError: (e) => { code = e } })
  assert.equal(code, 'synthesis-unsupported')
})
