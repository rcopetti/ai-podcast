import type { ServerEvent } from '../types'

export class InterviewSocket {
  private ws: WebSocket
  private audioTurn: number | null = null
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
    this.ws.onclose = () => this.onClose?.()
  }

  private send(type: string) { this.ws.send(JSON.stringify({ type })) }
  start() { this.send('start') }
  pause() { this.send('pause') }
  resume() { this.send('resume') }
  skip() { this.send('skip') }
  stop() { this.send('stop') }
  close() { this.ws.close() }
}
