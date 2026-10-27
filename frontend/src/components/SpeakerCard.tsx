interface Props {
  icon: string
  name: string
  role: string
  voice: string
  speaking: boolean
}

export function SpeakerCard({ icon, name, role, voice, speaking }: Props) {
  return (
    <div className={`speaker ${speaking ? 'speaking' : ''}`}>
      <div className="speaker-icon">{icon}</div>
      <div>
        <div className="speaker-name">{name}</div>
        <div className="speaker-role">{role}</div>
        <div className="speaker-voice">voice: {voice}</div>
      </div>
      {speaking && <div className="speaking-dot">● speaking</div>}
    </div>
  )
}
