import type { Status } from '../types'

interface Props {
  status: Status
  onPause: () => void
  onResume: () => void
  onSkip: () => void
  onStop: () => void
  onReset: () => void
  voices: string[]
  voiceHost: string
  voiceGuest: string
  onVoiceHost: (v: string) => void
  onVoiceGuest: (v: string) => void
  canReplay: boolean
  replayBusy: boolean
  onReplay: () => void
  onStopReplay: () => void
}

export function Controls({ status, onPause, onResume, onSkip, onStop, onReset,
                           voices, voiceHost, voiceGuest, onVoiceHost, onVoiceGuest,
                           canReplay, replayBusy, onReplay, onStopReplay }: Props) {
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
      {over && (
        <>
          <select value={voiceHost} onChange={e => onVoiceHost(e.target.value)}
                  disabled={replayBusy} title="Host voice">
            {!voices.includes(voiceHost) && <option value={voiceHost}>{voiceHost}</option>}
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
          <select value={voiceGuest} onChange={e => onVoiceGuest(e.target.value)}
                  disabled={replayBusy} title="Guest voice">
            {!voices.includes(voiceGuest) && <option value={voiceGuest}>{voiceGuest}</option>}
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
          {replayBusy
            ? <button onClick={onStopReplay} className="danger">⏹ Stop</button>
            : canReplay && <button onClick={onReplay}>↻ Replay</button>}
          <button onClick={onReset}>↺ New interview</button>
        </>
      )}
    </div>
  )
}
