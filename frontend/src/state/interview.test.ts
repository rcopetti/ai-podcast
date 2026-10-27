import { describe, it, expect } from 'vitest'
import { reducer, initialState } from './interview'

describe('interview reducer', () => {
  it('appends a message on turn_start and streams text', () => {
    let s = reducer(initialState, { type: 'turn_start', turn_id: 1, speaker: 'interviewer', label: 'Host', phase: 'intro', round: 0 })
    expect(s.messages).toHaveLength(1)
    expect(s.messages[0].text).toBe('')
    s = reducer(s, { type: 'text_delta', turn_id: 1, text: 'Hello ' })
    s = reducer(s, { type: 'text_delta', turn_id: 1, text: 'world' })
    expect(s.messages[0].text).toBe('Hello world')
  })

  it('keeps message order and marks audio errors', () => {
    let s = reducer(initialState, { type: 'turn_start', turn_id: 1, speaker: 'interviewer', label: 'Host', phase: 'intro', round: 0 })
    s = reducer(s, { type: 'turn_start', turn_id: 2, speaker: 'guest', label: 'Ada', phase: 'answer', round: 1 })
    s = reducer(s, { type: 'audio_error', turn_id: 2, message: 'x' })
    expect(s.messages[1].audioError).toBe(true)
    expect(s.messages[0].turnId).toBe(1)
  })

  it('hides a turn until it becomes the actively playing turn', () => {
    let s = reducer(initialState, { type: 'turn_start', turn_id: 1, speaker: 'interviewer', label: 'Host', phase: 'intro', round: 0 })
    s = reducer(s, { type: 'text_delta', turn_id: 1, text: 'secret' })
    // audio_start alone is too early — audio is buffered ahead of playback
    s = reducer(s, { type: 'audio_start', turn_id: 1, sample_rate: 24000, format: 's16le', channels: 1 })
    expect(s.messages[0].revealed).toBe(false)
    s = reducer(s, { type: 'heard', turn_id: 1 })
    expect(s.messages[0].revealed).toBe(true)
    expect(s.messages[0].text).toBe('secret')
  })

  it('hearing a later turn reveals all earlier turns', () => {
    let s = reducer(initialState, { type: 'turn_start', turn_id: 1, speaker: 'interviewer', label: 'Host', phase: 'intro', round: 0 })
    s = reducer(s, { type: 'turn_start', turn_id: 2, speaker: 'guest', label: 'Ada', phase: 'answer', round: 1 })
    s = reducer(s, { type: 'heard', turn_id: 2 })
    expect(s.messages.map(m => m.revealed)).toEqual([true, true])
  })

  it('reveals a turn whose audio errors so its text still shows', () => {
    let s = reducer(initialState, { type: 'turn_start', turn_id: 1, speaker: 'guest', label: 'Ada', phase: 'answer', round: 1 })
    s = reducer(s, { type: 'audio_error', turn_id: 1, message: 'x' })
    expect(s.messages[0].revealed).toBe(true)
    expect(s.messages[0].audioError).toBe(true)
  })

  it('tracks status and phase', () => {
    let s = reducer(initialState, { type: 'status', state: 'running' })
    expect(s.status).toBe('running')
    s = reducer(s, { type: 'phase', phase: 'question', round: 2 })
    expect(s.phase).toBe('question')
    expect(s.round).toBe(2)
  })

  it('sets error status on error events', () => {
    const s = reducer(initialState, { type: 'error', message: 'boom' })
    expect(s.status).toBe('error')
    expect(s.error).toBe('boom')
  })

  it('reset returns to initial state', () => {
    let s = reducer(initialState, { type: 'turn_start', turn_id: 1, speaker: 'guest', label: 'Ada', phase: 'intro', round: 0 })
    s = reducer(s, { type: 'reset' })
    expect(s).toEqual(initialState)
  })
})
