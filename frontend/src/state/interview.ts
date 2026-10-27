import type { ChatMessage, Phase, ServerEvent, Status } from '../types'

export interface InterviewState {
  status: Status
  phase: Phase | null
  round: number
  messages: ChatMessage[]
  speakingTurn: number | null
  error: string | null
}

export const initialState: InterviewState = {
  status: 'idle', phase: null, round: 0, messages: [], speakingTurn: null, error: null,
}

export type InterviewAction = ServerEvent | { type: 'reset' }

export function reducer(state: InterviewState, ev: InterviewAction): InterviewState {
  switch (ev.type) {
    case 'reset':
      return initialState
    case 'turn_start':
      return { ...state, messages: [...state.messages, {
        turnId: ev.turn_id, speaker: ev.speaker, label: ev.label,
        phase: ev.phase, round: ev.round, text: '' }] }
    case 'text_delta':
      return { ...state, messages: state.messages.map(m =>
        m.turnId === ev.turn_id ? { ...m, text: m.text + ev.text } : m) }
    case 'audio_error':
      return { ...state, messages: state.messages.map(m =>
        m.turnId === ev.turn_id ? { ...m, audioError: true } : m) }
    case 'phase':
      return { ...state, phase: ev.phase, round: ev.round }
    case 'status':
      return { ...state, status: ev.state }
    case 'error':
      return { ...state, status: 'error', error: ev.message }
    default:
      return state
  }
}
