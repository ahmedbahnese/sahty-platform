import test from 'node:test'
import assert from 'node:assert/strict'
import { createSerialQueue } from '../src/lib/serialQueue.js'

const tick = () => new Promise(resolve => setTimeout(resolve, 0))

test('serial queue runs one job at a time in order and reports queued ids', async () => {
  const states = []
  const queue = createSerialQueue(state => states.push(state))
  const order = []
  let releaseFirst
  const firstGate = new Promise(resolve => { releaseFirst = resolve })

  queue.enqueue('first', async () => { order.push('first:start'); await firstGate; order.push('first:end') })
  queue.enqueue('second', async () => { order.push('second') })
  queue.enqueue('third', async () => { order.push('third') })

  await tick()
  assert.deepEqual(order, ['first:start'])
  assert.deepEqual(queue.getState(), { running: true, runningId: 'first', queuedIds: ['second', 'third'] })

  releaseFirst()
  await tick()
  await tick()
  assert.deepEqual(order, ['first:start', 'first:end', 'second', 'third'])
  assert.deepEqual(queue.getState(), { running: false, runningId: null, queuedIds: [] })
  assert.ok(states.some(state => state.queuedIds.includes('second')))
})

test('a failing job does not stop later queued jobs', async () => {
  const queue = createSerialQueue()
  const order = []
  queue.enqueue('bad', async () => { order.push('bad'); throw new Error('boom') })
  queue.enqueue('good', async () => { order.push('good') })
  await tick()
  await tick()
  assert.deepEqual(order, ['bad', 'good'])
})


test('cancelCurrent aborts the running job and the queue moves on', async () => {
  const queue = createSerialQueue()
  const order = []
  queue.enqueue('slow', signal => new Promise((resolve, reject) => {
    order.push('slow:start')
    signal.addEventListener('abort', () => { order.push('slow:aborted'); reject(new Error('aborted')) })
  }))
  queue.enqueue('next', async () => { order.push('next') })
  await tick()
  queue.cancelCurrent()
  await tick()
  await tick()
  assert.deepEqual(order, ['slow:start', 'slow:aborted', 'next'])
  assert.deepEqual(queue.getState(), { running: false, runningId: null, queuedIds: [] })
})
