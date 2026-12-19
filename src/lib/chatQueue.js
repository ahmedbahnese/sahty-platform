import { useEffect, useRef, useState } from 'react'
import { createSerialQueue } from './serialQueue'

export { createSerialQueue }

export function useSerialQueue() {
  const [state, setState] = useState({ running: false, runningId: null, queuedIds: [] })
  const queueRef = useRef(null)
  if (!queueRef.current) queueRef.current = createSerialQueue(setState)

  useEffect(() => () => queueRef.current?.clearPending(), [])

  return {
    running: state.running,
    runningId: state.runningId,
    queuedIds: state.queuedIds,
    enqueue: (id, task) => queueRef.current.enqueue(id, task),
    clearPending: () => queueRef.current.clearPending(),
    cancelCurrent: () => queueRef.current.cancelCurrent(),
    isQueued: (id) => state.queuedIds.includes(id),
  }
}
