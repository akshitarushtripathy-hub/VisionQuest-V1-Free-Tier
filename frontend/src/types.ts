export type OrbState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'error'
export type ProviderName = 'groq' | 'ollama'

export interface ChatMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  created_at?: string
  provider?: ProviderName
  model?: string
}

export interface ProviderStatus {
  configured: boolean
  available: boolean
  model: string
  model_installed?: boolean
}

export interface VoiceProviderStatus {
  stt: { provider: string; configured: boolean; streaming: boolean }
  tts: { provider: string; configured: boolean; streaming: boolean }
  llm: { groq_configured: boolean }
}

export interface SystemStatus {
  backend: 'online' | 'offline'
  preferred_provider: 'auto' | ProviderName
  fallback_enabled: boolean
  providers: Record<ProviderName, ProviderStatus>
  voice?: VoiceProviderStatus
}

export interface AppSettings {
  preferred_provider: 'auto' | ProviderName
  fallback_enabled: boolean
  groq_model: string
  ollama_model: string
  groq_base_url: string
  ollama_base_url: string
  temperature: number
  max_tokens: number
}

export interface ServerEvent {
  type: string
  session_id?: string
  request_id?: string
  message?: ChatMessage | string
  messages?: ChatMessage[]
  content?: string
  provider?: ProviderName
  model?: string
  backend?: 'online' | 'offline'
  providers?: SystemStatus['providers']
  preferred_provider?: SystemStatus['preferred_provider']
  fallback_enabled?: boolean
  code?: string
  retryable?: boolean
  cancelled?: boolean
  text?: string
  final?: boolean
  state?: OrbState
}
