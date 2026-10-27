import { s16ToF32 } from './pcm'
import { TurnBuffer } from './turnBuffer'

const SAMPLE_RATE = 24000

export class PcmPlayer {
  private ctx = new AudioContext()
  private buffer = new TurnBuffer()
  private live: AudioBufferSourceNode[] = []
  private nextStart = 0
  onActiveTurn?: (turnId: number | null) => void

  beginTurn(turnId: number) {
    this.buffer.push(turnId, new Float32Array(0))  // registers turn order
    this.pump()
  }

  push(turnId: number, pcm: ArrayBuffer) {
    this.buffer.push(turnId, s16ToF32(pcm))
    this.pump()
  }

  endTurn(turnId: number) {
    this.buffer.close(turnId)
    this.checkFinished(turnId)
  }

  pause() { void this.ctx.suspend() }
  resume() { void this.ctx.resume() }

  skipCurrent() {
    const id = this.buffer.active()
    if (id === null) return
    this.live = this.live.filter(src => {
      if (this.sourceTurn.get(src) === id) {
        src.onended = null
        try { src.stop() } catch { /* already ended */ }
        return false
      }
      return true
    })
    this.buffer.skip(id)
    this.nextStart = 0  // all scheduled audio was just stopped
    this.pump()         // schedule the next turn's buffered chunks immediately
  }

  stopAll() {
    this.live.forEach(src => { src.onended = null; try { src.stop() } catch { /* ended */ } })
    this.live = []
    this.nextStart = 0
    this.buffer = new TurnBuffer()  // drop all queued turns/chunks
    if (this.ctx.state !== 'closed') {
      void this.ctx.suspend()
      void this.ctx.close().catch(() => {})  // close() rejects if already closing
    }
    this.onActiveTurn?.(null)
  }

  private sourceTurn = new WeakMap<AudioBufferSourceNode, number>()

  private pump() {
    const id = this.buffer.active()
    if (id === null) { this.onActiveTurn?.(null); return }
    let chunk: Float32Array | null
    while ((chunk = this.buffer.take(id)) !== null) {
      if (chunk.length === 0) continue
      const buf = this.ctx.createBuffer(1, chunk.length, SAMPLE_RATE)
      buf.copyToChannel(chunk as Float32Array<ArrayBuffer>, 0)
      const src = this.ctx.createBufferSource()
      src.buffer = buf
      src.connect(this.ctx.destination)
      const start = Math.max(this.ctx.currentTime + 0.03, this.nextStart)
      src.start(start)
      this.nextStart = start + buf.duration
      this.sourceTurn.set(src, id)
      this.live.push(src)
      src.onended = () => {
        this.live = this.live.filter(s => s !== src)
        src.disconnect()
        this.checkFinished(id)
      }
    }
    this.onActiveTurn?.(id)
    if (this.buffer.isClosed(id)) this.checkFinished(id)
  }

  private checkFinished(turnId: number) {
    if (!this.buffer.isClosed(turnId)) return
    if (this.buffer.active() !== turnId) return
    const playing = this.live.some(s => this.sourceTurn.get(s) === turnId)
    if (!playing && !this.buffer.hasChunks(turnId)) {
      this.buffer.drainTurn(turnId)
      this.pump()
    }
  }
}
