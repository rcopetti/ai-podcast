import type { RevoiceTurn, ServerEvent } from '../types'

export class InterviewSocket {
  private ws: WebSocket
  private audioTurn: number | null = null
  private pending: string[] = []
  onEvent?: (ev: ServerEvent) => void
  onAudio?: (turnId: number, chunk: ArrayBuffer) => void
  onClose?: () => void

  constructor(interviewId: string) {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    this.ws = new WebSocket(`${proto}://${location.host}/api/interviews/${interviewId}/stream`)
    this.ws.binaryType = 'arraybuffer'
    this.ws.onmessage = (e) => {
      if (typeof e.data === 'string') {
        const ev = JSON.parse(e.data) as ServerEvent
        if (ev.type === 'audio_start') this.audioTurn = ev.turn_id
        if (ev.type === 'audio_end') this.audioTurn = null
        this.onEvent?.(ev)
      } else if (this.audioTurn !== null) {
        this.onAudio?.(this.audioTurn, e.data as ArrayBuffer)
      }
    }
    this.ws.onopen = () => {
      for (const msg of this.pending) this.ws.send(msg)
      this.pending = []
    }
    this.ws.onclose = () => this.onClose?.()
  }

  private send(type: string, extra?: Record<string, unknown>) {
    const msg = JSON.stringify({ type, ...extra })
    if (this.ws.readyState === WebSocket.OPEN) this.ws.send(msg)
    else if (this.ws.readyState === WebSocket.CONNECTING) this.pending.push(msg)
    // CLOSING/CLOSED: drop silently
  }
  start() { this.send('start') }
  pause() { this.send('pause') }
  resume() { this.send('resume') }
  skip(turnId?: number) {
    // turnId = the turn the user is hearing; server only cancels generation
    // if it is still producing that same turn
    this.send('skip', turnId === undefined ? undefined : { turn_id: turnId })
  }
  stop() { this.send('stop') }
  revoice(turns: RevoiceTurn[], voiceHost: string, voiceGuest: string) {
    this.send('revoice', { turns, voice_host: voiceHost, voice_guest: voiceGuest })
  }
  close() {
    this.pending = []
    this.ws.onclose = null  // intentional close: don't report via onClose
    this.ws.close()
  }
}
