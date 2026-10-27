import { useEffect, useState } from 'react'
import { createInterview, fetchVoices } from '../api/rest'
import type { Persona } from '../types'

interface Props {
  onCreated: (id: string, persona: Persona, subject: string,
              voices: { host: string; guest: string }) => void
  onError: (msg: string) => void
}

export function SetupForm({ onCreated, onError }: Props) {
  const [subject, setSubject] = useState('')
  const [hint, setHint] = useState('')
  const [voices, setVoices] = useState<string[]>([])
  const [hostVoice, setHostVoice] = useState('Preston')
  const [guestVoice, setGuestVoice] = useState('Maeve')
  const [busy, setBusy] = useState(false)

  useEffect(() => { fetchVoices().then(setVoices).catch(() => setVoices([])) }, [])

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (!subject.trim()) return
    setBusy(true)
    try {
      const { id, persona } = await createInterview({
        subject: subject.trim(),
        guest_hint: hint.trim() || undefined,
        voice_host: hostVoice, voice_guest: guestVoice,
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
          <select value={hostVoice} onChange={e => setHostVoice(e.target.value)}>
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
        <label>Guest voice
          <select value={guestVoice} onChange={e => setGuestVoice(e.target.value)}>
            {voices.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
        </label>
      </div>
      <button type="submit" disabled={busy || !subject.trim()}>
        {busy ? 'Casting guest…' : 'Prepare interview'}
      </button>
    </form>
  )
}
