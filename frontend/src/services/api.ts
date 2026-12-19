import type { AppSettings, SystemStatus } from '../types'

export const API_BASE = `http://${window.location.hostname}:8001`
export const WS_URL = `ws://${window.location.hostname}:8001/ws`
export const VOICE_WS_URL = `ws://${window.location.hostname}:8001/ws/voice`

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!response.ok) throw new Error(`Backend request failed (${response.status})`)
  return response.json() as Promise<T>
}

export function getStatus() {
  return request<SystemStatus>('/api/status')
}

export function getSettings() {
  return request<AppSettings>('/api/settings')
}

export function saveSettings(settings: Partial<AppSettings>) {
  return request<AppSettings>('/api/settings', { method: 'PUT', body: JSON.stringify(settings) })
}
