import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { InterviewSocket } from './ws'
import type { ServerEvent } from '../types'

class MockWebSocket {
  static instances: MockWebSocket[] = []
  binaryType = ''
  sent: string[] = []
  closed = false
  onmessage: ((e: { data: unknown }) => void) | null = null
  onclose: (() => void) | null = null
  url: string
  constructor(url: string) { this.url = url; MockWebSocket.instances.push(this) }
  send(data: string) { this.sent.push(data) }
  close() { this.closed = true }
}

beforeEach(() => {
  MockWebSocket.instances = []
  vi.stubGlobal('WebSocket', MockWebSocket)
  vi.stubGlobal('location', { protocol: 'http:', host: 'localhost:5173' })
})
afterEach(() => vi.unstubAllGlobals())

function connect(id = 'abc123') {
  const sock = new InterviewSocket(id)
  const ws = MockWebSocket.instances[0]
  return { sock, ws }
}

describe('InterviewSocket', () => {
  it('connects to the same-origin stream endpoint with arraybuffer binary type', () => {
    const { ws } = connect('iid-1')
    expect(ws.url).toBe('ws://localhost:5173/api/interviews/iid-1/stream')
    expect(ws.binaryType).toBe('arraybuffer')
  })

  it('uses wss when the page is served over https', () => {
    vi.stubGlobal('location', { protocol: 'https:', host: 'example.com' })
    const { ws } = connect('x')
    expect(ws.url).toBe('wss://example.com/api/interviews/x/stream')
  })

  it('routes JSON events to onEvent and binary frames to the active audio turn', () => {
    const { sock, ws } = connect()
    const events: ServerEvent[] = []
    const audio: [number, ArrayBuffer][] = []
    sock.onEvent = ev => events.push(ev)
    sock.onAudio = (t, c) => audio.push([t, c])

    const chunk = new ArrayBuffer(4)
    ws.onmessage?.({ data: chunk })  // binary before audio_start is dropped
    ws.onmessage?.({ data: JSON.stringify({ type: 'audio_start', turn_id: 3, sample_rate: 24000, format: 'pcm_s16le', channels: 1 }) })
    ws.onmessage?.({ data: chunk })
    ws.onmessage?.({ data: JSON.stringify({ type: 'audio_end', turn_id: 3 }) })
    ws.onmessage?.({ data: chunk })  // dropped — turn closed

    expect(events.map(e => e.type)).toEqual(['audio_start', 'audio_end'])
    expect(audio).toEqual([[3, chunk]])
  })

  it('sends JSON control frames', () => {
    const { sock, ws } = connect()
    sock.start(); sock.pause(); sock.resume(); sock.skip(); sock.stop()
    expect(ws.sent).toEqual([
      '{"type":"start"}', '{"type":"pause"}', '{"type":"resume"}',
      '{"type":"skip"}', '{"type":"stop"}',
    ])
  })

  it('fires onClose and closes the socket', () => {
    const { sock, ws } = connect()
    let closed = false
    sock.onClose = () => { closed = true }
    ws.onclose?.()
    expect(closed).toBe(true)
    sock.close()
    expect(ws.closed).toBe(true)
  })
})
