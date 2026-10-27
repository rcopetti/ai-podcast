import type { CreateInterviewResponse } from '../types'

export async function fetchVoices(): Promise<string[]> {
  const r = await fetch('/api/voices')
  if (!r.ok) throw new Error((await r.json()).detail ?? `HTTP ${r.status}`)
  return (await r.json()).voices as string[]
}

export function voiceSampleUrl(voice: string): string {
  return `/api/voices/${encodeURIComponent(voice)}/sample`
}

export async function createInterview(body: {
  subject: string; guest_hint?: string; voice_host?: string; voice_guest?: string
  questions?: number; level?: string
}): Promise<CreateInterviewResponse> {
  const r = await fetch('/api/interviews', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!r.ok) throw new Error((await r.json()).detail ?? `HTTP ${r.status}`)
  return r.json()
}
