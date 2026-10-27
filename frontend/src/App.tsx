import { useCallback, useEffect, useReducer, useRef, useState } from 'react'
import { fetchVoices } from './api/rest'
import { InterviewSocket } from './api/ws'
import { PcmPlayer } from './audio/player'
import { Controls } from './components/Controls'
import { SetupForm } from './components/SetupForm'
import { SpeakerCard } from './components/SpeakerCard'
import { Transcript } from './components/Transcript'
import { initialState, reducer } from './state/interview'
import type { Persona, Status } from './types'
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
  const [recordedVoices, setRecordedVoices] = useState({ host: 'Preston', guest: 'Maeve' })
  const [voiceStarted, setVoiceStarted] = useState(false)
  const [replaying, setReplaying] = useState(false)
  const [revoicing, setRevoicing] = useState(false)
  const [allVoices, setAllVoices] = useState<string[]>([])
  const sockRef = useRef<InterviewSocket | null>(null)
  const playerRef = useRef<PcmPlayer | null>(null)
  const statusRef = useRef<Status>('idle')

  useEffect(() => { fetchVoices().then(setAllVoices).catch(() => setAllVoices([])) }, [])

  const onCreated = useCallback((id: string, p: Persona, subj: string,
                                 v: { host: string; guest: string }) => {
    setInterviewId(id); setPersona(p); setSubject(subj)
    setVoiceNames(v); setRecordedVoices(v); setSetupError(null)
  }, [])

  function makePlayer() {
    const player = new PcmPlayer()
    player.onActiveTurn = setSpeakingTurn
    player.onReplayEnd = () => setReplaying(false)
    return player
  }

  function start() {
    if (!interviewId || sockRef.current) return
    const sock = new InterviewSocket(interviewId)
    const player = makePlayer()
    sock.onEvent = ev => {
      if (ev.type === 'status') statusRef.current = ev.state
      if (ev.type === 'error') statusRef.current = 'error'
      dispatch(ev)
      if (ev.type === 'audio_start' || ev.type === 'audio_error') setVoiceStarted(true)
      if (ev.type === 'audio_start') player.beginTurn(ev.turn_id)
      if (ev.type === 'audio_end') player.endTurn(ev.turn_id)
      // 'done' drains naturally; 'stopped'/'error' cut playback off
      if ((ev.type === 'status' && ev.state === 'stopped') || ev.type === 'error') player.stopAll()
    }
    sock.onAudio = (tid, chunk) => player.push(tid, chunk)
    sock.onClose = () => {
      if (!['done', 'error', 'stopped'].includes(statusRef.current)) {
        dispatch({ type: 'status', state: 'stopped' })
      }
    }
    sockRef.current = sock
    playerRef.current = player
    setStarted(true)
    dispatch({ type: 'status', state: 'connecting' })  // feedback while the model loads
    sock.start()
  }

  function revoice() {
    if (!interviewId || revoicing) return
    const turns = state.messages
      .filter(m => m.text.trim() !== '')
      .map(m => ({ turn_id: m.turnId, speaker: m.speaker, text: m.text }))
    if (!turns.length) return
    playerRef.current?.stopAll()
    const player = makePlayer()
    const voices = { ...voiceNames }
    const sock = new InterviewSocket(interviewId)
    sock.onEvent = ev => {
      if (ev.type === 'audio_start') player.beginTurn(ev.turn_id)
      if (ev.type === 'audio_end') player.endTurn(ev.turn_id)
      if (ev.type === 'audio_error') dispatch(ev)  // flags the bubble
      if (ev.type === 'error') { dispatch(ev); setRevoicing(false) }
      // revoice statuses are not dispatched: the interview stays in over-state
      if (ev.type === 'status' && (ev.state === 'done' || ev.state === 'stopped')) {
        setRevoicing(false)
        setRecordedVoices(voices)
      }
    }
    sock.onAudio = (tid, chunk) => player.push(tid, chunk)
    sock.onClose = () => setRevoicing(false)
    sockRef.current = sock
    playerRef.current = player
    setRevoicing(true)
    sock.revoice(turns, voices.host, voices.guest)
  }

  function replay() {
    const player = playerRef.current
    if (!player || replaying || revoicing) return
    const sameVoices = voiceNames.host === recordedVoices.host
                    && voiceNames.guest === recordedVoices.guest
    if (sameVoices && player.hasRecording()) {
      setReplaying(true)
      player.replay()
    } else {
      revoice()
    }
  }

  function stopReplay() {
    if (revoicing) sockRef.current?.close()
    playerRef.current?.stopReplay()
    setRevoicing(false)
    setReplaying(false)
  }

  useEffect(() => () => { sockRef.current?.close(); playerRef.current?.stopAll() }, [])

  function reset() {
    sockRef.current?.close(); playerRef.current?.stopAll()
    sockRef.current = null; playerRef.current = null
    setInterviewId(null); setPersona(null); setStarted(false); setSpeakingTurn(null)
    setVoiceStarted(false); setReplaying(false); setRevoicing(false)
    statusRef.current = 'idle'
    dispatch({ type: 'reset' })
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
          onSkip={() => { sockRef.current?.skip(speakingTurn ?? undefined); playerRef.current?.skipCurrent() }}
          onStop={() => { sockRef.current?.stop(); playerRef.current?.stopAll() }}
          onReset={reset}
          voices={allVoices}
          voiceHost={voiceNames.host}
          voiceGuest={voiceNames.guest}
          onVoiceHost={v => setVoiceNames(s => ({ ...s, host: v }))}
          onVoiceGuest={v => setVoiceNames(s => ({ ...s, guest: v }))}
          canReplay={state.messages.some(m => m.text.trim() !== '')}
          replayBusy={replaying || revoicing}
          onReplay={replay}
          onStopReplay={stopReplay}
        />
      </div>
      <div className="speakers">
        <SpeakerCard icon="🎙" name="Host" role="Interviewer" voice={voiceNames.host}
          speaking={speakingMsg?.speaker === 'interviewer'} />
        <SpeakerCard icon="👤" name={persona.name} role={persona.role} voice={voiceNames.guest}
          speaking={speakingMsg?.speaker === 'guest'} />
      </div>
      {state.error && <div className="error-banner">{state.error}</div>}
      {voiceStarted && <Transcript messages={state.messages} speakingTurn={speakingTurn} />}
      {!started && <button className="start-btn" onClick={start}>▶ Start interview</button>}
    </>
  )
}
