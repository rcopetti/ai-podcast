import { useEffect, useRef } from 'react'
import type { ChatMessage } from '../types'

export function Transcript({ messages, speakingTurn }: { messages: ChatMessage[]; speakingTurn: number | null }) {
  const endRef = useRef<HTMLDivElement>(null)
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])

  return (
    <div className="transcript">
      {messages.filter(m => m.revealed).map(m => (
        <div key={m.turnId} className={`bubble ${m.speaker} ${m.turnId === speakingTurn ? 'live' : ''}`}>
          <div className="bubble-label">{m.label}</div>
          <div className="bubble-text">{m.text}{m.text === '' && <span className="caret">▌</span>}</div>
          {m.audioError && <div className="audio-error">audio unavailable</div>}
        </div>
      ))}
      <div ref={endRef} />
    </div>
  )
}
