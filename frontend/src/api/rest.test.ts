import { describe, it, expect, vi, afterEach } from 'vitest'
import { fetchVoices, createInterview, voiceSampleUrl } from './rest'

afterEach(() => vi.unstubAllGlobals())

function mockFetch(impl: (url: string, init?: RequestInit) => object) {
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => impl(url, init)))
}

describe('rest api', () => {
  it('fetchVoices returns the voices array', async () => {
    mockFetch(() => ({ ok: true, json: async () => ({ voices: ['Preston', 'Maeve'] }) }))
    await expect(fetchVoices()).resolves.toEqual(['Preston', 'Maeve'])
  })

  it('voiceSampleUrl builds the encoded sample URL', () => {
    expect(voiceSampleUrl('Maeve')).toBe('/api/voices/Maeve/sample')
    expect(voiceSampleUrl('a voice')).toBe('/api/voices/a%20voice/sample')
  })

  it('fetchVoices throws on failure', async () => {
    mockFetch(() => ({ ok: false, status: 503, json: async () => ({ detail: 'tts down' }) }))
    await expect(fetchVoices()).rejects.toThrow('tts down')
  })

  it('createInterview posts JSON and returns id + persona', async () => {
    mockFetch((url, init) => {
      expect(url).toBe('/api/interviews')
      expect(init?.method).toBe('POST')
      expect(JSON.parse(init?.body as string)).toEqual({ subject: 'Rust vs Go', voice_host: 'Preston' })
      return { ok: true, json: async () => ({ id: 'iid-9', persona: { name: 'Ada', role: 'eng', bio: 'b' } }) }
    })
    const r = await createInterview({ subject: 'Rust vs Go', voice_host: 'Preston' })
    expect(r.id).toBe('iid-9')
    expect(r.persona.name).toBe('Ada')
  })

  it('createInterview throws the server detail on failure', async () => {
    mockFetch(() => ({ ok: false, status: 500, json: async () => ({ detail: 'ollama down' }) }))
    await expect(createInterview({ subject: 'x' })).rejects.toThrow('ollama down')
  })
})
