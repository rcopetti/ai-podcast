import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { InterviewSocket } from './api/ws'
import { PcmPlayer } from './audio/player'
import { Controls } from './components/Controls'
import { SetupForm } from './components/SetupForm'
import { SpeakerCard } from './components/SpeakerCard'
import { Transcript } from './components/Transcript'
import { initialState, reducer } from './state/interview'
import type { Persona } from './types'
import './App.css'

export default function App() {
  const [state, dispatch] = useReducer(reducer, initialState)
  const [interviewId, setInterviewId] = useState<string | null>(null)
  const [persona, setPersona] = useState<Persona | null>(null)
  const [subject, setSubject] = useState('')
  const [setupError, setSetupError] = useState<string | null>(null)
  const [started, setStarted] = useState(false)
  const [speakingTurn, setSpeakingTurn] = useState<number | null>(null)
  const [voiceNames, setVoiceNames] = useState({ host: 'Preston', guest: 'Maeve' })
  const sockRef = useRef<InterviewSocket | null>(null)
  const playerRef = useRef<PcmPlayer | null>(null)

  const onCreated = useCallback((id: string, p: Persona, subj: string,
                                 v: { host: string; guest: string }) => {
    setInterviewId(id); setPersona(p); setSubject(subj)
    setVoiceNames(v); setSetupError(null)
  }, [])

  function start() {
    if (!interviewId) return
    const sock = new InterviewSocket(interviewId)
    const player = new PcmPlayer()
    player.onActiveTurn = setSpeakingTurn
    sock.onEvent = ev => {
      dispatch(ev)
      if (ev.type === 'audio_start') player.beginTurn(ev.turn_id)
      if (ev.type === 'audio_end') player.endTurn(ev.turn_id)
      if (ev.type === 'status' && (ev.state === 'done' || ev.state === 'stopped')) player.stopAll()
    }
    sock.onAudio = (tid, chunk) => player.push(tid, chunk)
    sock.onClose = () => dispatch({ type: 'status', state: 'stopped' })
    sockRef.current = sock
    playerRef.current = player
    setStarted(true)
    sock.start()
  }

  useEffect(() => () => { sockRef.current?.close(); playerRef.current?.stopAll() }, [])

  function reset() {
    sockRef.current?.close(); playerRef.current?.stopAll()
    sockRef.current = null; playerRef.current = null
    setInterviewId(null); setPersona(null); setStarted(false); setSpeakingTurn(null)
    dispatch({ type: 'status', state: 'idle' })
  }

  if (!interviewId || !persona) {
    return (
      <>
        {setupError && <div className="error-banner">{setupError}</div>}
        <SetupForm onCreated={onCreated} onError={setSetupError} />
      </>
    )
  }

  const speakingMsg = state.messages.find(m => m.turnId === speakingTurn)

  return (
    <>
      <div className="topbar">
        <span className="subject">AI Interview · {subject}</span>
        <Controls
          status={state.status}
          onPause={() => { sockRef.current?.pause(); playerRef.current?.pause() }}
          onResume={() => { sockRef.current?.resume(); playerRef.current?.resume() }}
          onSkip={() => { sockRef.current?.skip(); playerRef.current?.skipCurrent() }}
          onStop={() => { sockRef.current?.stop(); playerRef.current?.stopAll() }}
          onReset={reset}
        />
      </div>
      <div className="speakers">
        <SpeakerCard icon="🎙" name="Host" role="Interviewer" voice={voiceNames.host}
          speaking={speakingMsg?.speaker === 'interviewer'} />
        <SpeakerCard icon="👤" name={persona.name} role={persona.role} voice={voiceNames.guest}
          speaking={speakingMsg?.speaker === 'guest'} />
      </div>
      {state.error && <div className="error-banner">{state.error}</div>}
      <Transcript messages={state.messages} speakingTurn={speakingTurn} />
      {!started && <button className="start-btn" onClick={start}>▶ Start interview</button>}
    </>
  )
}
