export type Speaker = 'interviewer' | 'guest'
export type Phase = 'intro' | 'question' | 'answer' | 'followup' | 'followup_answer' | 'closing'
export type Status = 'idle' | 'connecting' | 'running' | 'paused' | 'done' | 'stopped' | 'error'

export interface Persona { name: string; role: string; bio: string }

export interface ChatMessage {
  turnId: number
  speaker: Speaker
  label: string
  phase: Phase
  round: number
  text: string
  revealed: boolean  // becomes true when this turn's audio starts
  audioError?: boolean
}

export type ServerEvent =
  | { type: 'turn_start'; turn_id: number; speaker: Speaker; label: string; phase: Phase; round: number }
  | { type: 'text_delta'; turn_id: number; text: string }
  | { type: 'turn_end'; turn_id: number }
  | { type: 'audio_start'; turn_id: number; sample_rate: number; format: string; channels: number }
  | { type: 'audio_end'; turn_id: number }
  | { type: 'audio_error'; turn_id: number; message: string }
  | { type: 'phase'; phase: Phase; round: number }
  | { type: 'status'; state: Status }
  | { type: 'error'; message: string }

export interface CreateInterviewResponse { id: string; persona: Persona }

export interface RevoiceTurn { turn_id: number; speaker: Speaker; text: string }
