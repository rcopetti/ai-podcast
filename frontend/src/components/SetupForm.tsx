import { useEffect, useRef, useState } from 'react'
import { createInterview, fetchVoices, voiceSampleUrl } from '../api/rest'
import type { Persona } from '../types'

interface Props {
  onCreated: (id: string, persona: Persona, subject: string,
              voices: { host: string; guest: string }) => void
  onError: (msg: string) => void
}

const LEVELS = [
  { value: 'kids', label: 'Kids' },
  { value: 'teen', label: 'Teenagers' },
  { value: 'general', label: 'General audience' },
  { value: 'curious', label: 'Curious beginner' },
  { value: 'student', label: 'University student' },
  { value: 'professional', label: 'Professional' },
  { value: 'technical', label: 'Technical expert' },
  { value: 'academic', label: 'Academic / formal' },
]

export function SetupForm({ onCreated, onError }: Props) {
  const [subject, setSubject] = useState('')
  const [hint, setHint] = useState('')
  const [voices, setVoices] = useState<string[]>([])
  const [hostVoice, setHostVoice] = useState('Preston')
  const [guestVoice, setGuestVoice] = useState('Maeve')
  const [questions, setQuestions] = useState(3)
  const [level, setLevel] = useState('general')
  const [busy, setBusy] = useState(false)
  const sampleRef = useRef<HTMLAudioElement | null>(null)

  useEffect(() => { fetchVoices().then(setVoices).catch(() => setVoices([])) }, [])

  function previewVoice(voice: string) {
    sampleRef.current?.pause()
    const audio = new Audio(voiceSampleUrl(voice))
    sampleRef.current = audio
    audio.play().catch(() => {})  // autoplay blocked or TTS down — ignore
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!subject.trim()) return
    setBusy(true)
    try {
      const { id, persona } = await createInterview({
        subject: subject.trim(),
        guest_hint: hint.trim() || undefined,
        voice_host: hostVoice, voice_guest: guestVoice,
        questions, level,
      })
      onCreated(id, persona, subject.trim(), { host: hostVoice, guest: guestVoice })
    } catch (err) {
      onError(err instanceof Error ? err.message : String(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="setup" onSubmit={submit}>
      <h1>AI Interview</h1>
      <label>Interview subject
        <input value={subject} onChange={e => setSubject(e.target.value)}
               placeholder="e.g. Rust vs Go, the future of local LLMs" required />
      </label>
      <label>Guest hint <span className="dim">(optional)</span>
        <input value={hint} onChange={e => setHint(e.target.value)}
               placeholder="e.g. a skeptical climate scientist" />
      </label>
      <div className="voices">
        <label>Host voice
          <select value={hostVoice} onChange={e => {
            setHostVoice(e.target.value)
            previewVoice(e.target.value)
          }}>
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
        <label>Guest voice
          <select value={guestVoice} onChange={e => {
            setGuestVoice(e.target.value)
            previewVoice(e.target.value)
          }}>
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
      </div>
      <div className="voices">
        <label>Interview length
          <select value={questions} onChange={e => setQuestions(Number(e.target.value))}>
            {Array.from({ length: 8 }, (_, i) => i + 3)
              .map(n => <option key={n} value={n}>{n} questions</option>)}
          </select>
        </label>
        <label>Speech level
          <select value={level} onChange={e => setLevel(e.target.value)}>
            {LEVELS.map(l => <option key={l.value} value={l.value}>{l.label}</option>)}
          </select>
        </label>
      </div>
      <button type="submit" disabled={busy || !subject.trim()}>
        {busy ? 'Casting guest…' : 'Prepare interview'}
      </button>
    </form>
  )
}
