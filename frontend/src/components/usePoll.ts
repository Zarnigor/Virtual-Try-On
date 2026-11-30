import { useState, useEffect } from 'react'
import { getJob, type Job } from '../api/jobs'

/** Fast polls while a job is likely to finish (renders take ~1-3 s), then back off. */
export const POLL_FAST_MS = 500
export const POLL_SLOW_MS = 2000
export const POLL_FAST_FOR_MS = 15000

export function pollDelay(elapsedMs: number): number {
  return elapsedMs < POLL_FAST_FOR_MS ? POLL_FAST_MS : POLL_SLOW_MS
}

export function usePoll(jobId: number | null) {
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!jobId) return
    let timer: ReturnType<typeof setTimeout> | null = null
    let stopped = false
    const started = Date.now()

    const poll = async () => {
      try {
        const { data } = await getJob(jobId)
        if (stopped) return
        setJob(data)
        if (data.status === 'done' || data.status === 'failed') return
      } catch {
        if (!stopped) setError('Ish holatini olishda xato')
        return
      }
      if (!stopped) timer = setTimeout(poll, pollDelay(Date.now() - started))
    }

    poll()

    return () => {
      stopped = true
      if (timer) clearTimeout(timer)
    }
  }, [jobId])

  return { job, error }
}
