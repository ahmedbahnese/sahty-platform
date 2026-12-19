/**
 * طابور تسلسلي لطلبات المساعد: طلب واحد فقط في التنفيذ، والباقي ينتظر
 * بالترتيب. ده بيمنع لخبطة الردود واستهلاك الحصة بطلبين متوازيين،
 * وبيخلي الكتابة والمرفق والميكروفون مفتوحين أثناء عمل المساعد.
 */
export function createSerialQueue(onState = () => {}) {
  const pending = []
  let runningId = null
  let runningController = null
  let generation = 0

  const emit = () => onState({
    running: runningId !== null,
    runningId,
    queuedIds: pending.map(job => job.id),
  })

  const pump = async () => {
    if (runningId !== null) return
    const job = pending.shift()
    if (!job) {
      emit()
      return
    }
    runningId = job.id
    runningController = new AbortController()
    emit()
    try {
      await job.task(runningController.signal)
    } catch {
      // كل مهمة بتعرض خطأها بنفسها؛ خطأ واحدة ما يوقفش الطابور.
    } finally {
      runningId = null
      runningController = null
      emit()
      void pump()
    }
  }

  return {
    enqueue(id, task) {
      pending.push({ id, task, generation })
      emit()
      void pump()
    },
    cancelCurrent() {
      runningController?.abort()
    },
    clearPending() {
      pending.length = 0
      generation += 1
      runningController?.abort()
      emit()
    },
    getState() {
      return {
        running: runningId !== null,
        runningId,
        queuedIds: pending.map(job => job.id),
      }
    },
  }
}

