import { describe, expect, it } from 'vitest'
import { POLL_FAST_FOR_MS, POLL_FAST_MS, POLL_SLOW_MS, pollDelay } from './usePoll'

describe('pollDelay', () => {
  it('polls fast while a job is likely to finish, then backs off', () => {
    expect(pollDelay(0)).toBe(POLL_FAST_MS)
    expect(pollDelay(POLL_FAST_FOR_MS - 1)).toBe(POLL_FAST_MS)
    expect(pollDelay(POLL_FAST_FOR_MS)).toBe(POLL_SLOW_MS)
    expect(pollDelay(60000)).toBe(POLL_SLOW_MS)
  })
})
