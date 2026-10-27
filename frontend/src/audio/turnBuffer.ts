export class TurnBuffer {
  private order: number[] = []
  private chunks = new Map<number, Float32Array[]>()
  private closed = new Set<number>()
  private drained = new Set<number>()

  push(turnId: number, chunk: Float32Array) {
    this.track(turnId)
    this.chunks.get(turnId)!.push(chunk)
  }

  close(turnId: number) {
    this.track(turnId)
    this.closed.add(turnId)
  }

  skip(turnId: number) {
    this.chunks.set(turnId, [])
    this.closed.add(turnId)
    this.drained.add(turnId)
  }

  active(): number | null {
    // A turn is finished only once it has been both fully drained and closed;
    // a drained-but-still-open turn remains active until audio_end arrives.
    return this.order.find(id => !(this.drained.has(id) && this.closed.has(id))) ?? null
  }

  take(turnId: number): Float32Array | null {
    return this.chunks.get(turnId)?.shift() ?? null
  }

  isClosed(turnId: number): boolean {
    return this.closed.has(turnId)
  }

  hasChunks(turnId: number): boolean {
    return (this.chunks.get(turnId)?.length ?? 0) > 0
  }

  drainTurn(turnId: number) {
    this.drained.add(turnId)
  }

  private track(turnId: number) {
    if (!this.chunks.has(turnId)) {
      this.chunks.set(turnId, [])
      this.order.push(turnId)
    }
  }
}
