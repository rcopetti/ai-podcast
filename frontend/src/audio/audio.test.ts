import { describe, it, expect } from 'vitest'
import { s16ToF32 } from './pcm'
import { TurnBuffer } from './turnBuffer'

describe('s16ToF32', () => {
  it('converts little-endian s16 to float', () => {
    const buf = new ArrayBuffer(4)
    const v = new DataView(buf)
    v.setInt16(0, 0, true); v.setInt16(2, 16384, true)
    const out = s16ToF32(buf)
    expect(out[0]).toBe(0)
    expect(out[1]).toBeCloseTo(0.5)
  })
})

describe('TurnBuffer', () => {
  it('serves turns in order and respects close()', () => {
    const tb = new TurnBuffer()
    tb.push(1, new Float32Array([1])); tb.close(1)
    tb.push(2, new Float32Array([2])); tb.close(2)
    tb.push(3, new Float32Array([3]))
    expect(tb.active()).toBe(1)
    tb.drainTurn(1)
    expect(tb.active()).toBe(2)
    tb.drainTurn(2)
    expect(tb.active()).toBe(3)
    tb.drainTurn(3)
    expect(tb.active()).toBe(3)  // still active: not closed yet
    tb.close(3)
    tb.drainTurn(3)
    expect(tb.active()).toBe(null)
  })

  it('skips a turn', () => {
    const tb = new TurnBuffer()
    tb.push(1, new Float32Array([1])); tb.close(1)
    tb.push(2, new Float32Array([2])); tb.close(2)
    tb.skip(1)
    expect(tb.active()).toBe(2)
  })

  it('reports pending chunks via hasChunks', () => {
    const tb = new TurnBuffer()
    tb.push(1, new Float32Array([1]))
    expect(tb.hasChunks(1)).toBe(true)
    tb.take(1)
    expect(tb.hasChunks(1)).toBe(false)
  })
})
