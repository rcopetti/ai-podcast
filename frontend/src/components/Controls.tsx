import type { Status } from '../types'

interface Props {
  status: Status
  onPause: () => void
  onResume: () => void
  onSkip: () => void
  onStop: () => void
  onReset: () => void
}

export function Controls({ status, onPause, onResume, onSkip, onStop, onReset }: Props) {
  const running = status === 'running'
  const paused = status === 'paused'
  const over = status === 'done' || status === 'stopped' || status === 'error'
  return (
    <div className="controls">
      {status === 'connecting' && <button disabled>Connecting…</button>}
      {running && <button onClick={onPause}>⏸ Pause</button>}
      {paused && <button onClick={onResume}>▶ Resume</button>}
      {(running || paused) && <button onClick={onSkip}>⏭ Skip turn</button>}
      {(running || paused) && <button onClick={onStop} className="danger">⏹ Stop</button>}
      {over && <button onClick={onReset}>↺ New interview</button>}
    </div>
  )
}
