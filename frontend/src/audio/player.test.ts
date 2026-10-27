import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { PcmPlayer } from './player'

class MockBuffer {
  duration: number
  constructor(len: number, rate: number) { this.duration = len / rate }
  copyToChannel() {}
}

class MockSource {
  buffer: MockBuffer | null = null
  onended: (() => void) | null = null
  started = false
  connect() { return this }
  start() { this.started = true }
  stop() {}
  disconnect() {}
}

class MockAudioContext {
  currentTime = 0
  state = 'running'
  destination = {}
  sources: MockSource[] = []
  createBuffer(_ch: number, len: number, rate: number) { return new MockBuffer(len, rate) }
  createBufferSource() { const s = new MockSource(); this.sources.push(s); return s }
  suspend() { return Promise.resolve() }
  resume() { return Promise.resolve() }
  close() { this.state = 'closed'; return Promise.resolve() }
}

let ctxs: MockAudioContext[] = []

beforeEach(() => {
  ctxs = []
  vi.stubGlobal('AudioContext', class extends MockAudioContext {
    constructor() { super(); ctxs.push(this) }
  })
})
afterEach(() => vi.unstubAllGlobals())

const PCM = new ArrayBuffer(48)  // 24 s16 samples

describe('PcmPlayer', () => {
  it('schedules the next buffered turn immediately after skipCurrent', () => {
    const p = new PcmPlayer()
    p.beginTurn(1); p.push(1, PCM); p.endTurn(1)
    p.beginTurn(2); p.push(2, PCM); p.endTurn(2)
    expect(ctxs[0].sources).toHaveLength(1)  // only the active turn was scheduled
    p.skipCurrent()
    expect(ctxs[0].sources).toHaveLength(2)  // turn 2 scheduled — no stall
    expect(ctxs[0].sources[1].started).toBe(true)
  })

  it('stopAll closes the context and is idempotent', () => {
    const p = new PcmPlayer()
    p.beginTurn(1); p.push(1, PCM); p.endTurn(1)
    p.stopAll()
    expect(ctxs[0].state).toBe('closed')
    expect(() => p.stopAll()).not.toThrow()
    expect(ctxs[0].state).toBe('closed')
  })
})
