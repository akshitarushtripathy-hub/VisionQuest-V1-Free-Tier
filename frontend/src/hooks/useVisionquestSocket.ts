import { useCallback, useEffect, useRef, useState } from 'react'
import { WS_URL } from '../services/api'
import type { ChatMessage, ServerEvent } from '../types'

interface SocketCallbacks {
  onEvent: (event: ServerEvent) => void
  onConnection: (connected: boolean) => void
}

export function useVisionquestSocket(sessionId: string, callbacks: SocketCallbacks) {
  const socketRef = useRef<WebSocket | null>(null)
  const callbacksRef = useRef(callbacks)
  const [connected, setConnected] = useState(false)
  const [attempt, setAttempt] = useState(0)
  callbacksRef.current = callbacks

  useEffect(() => {
    let active = true
    let retryTimer: number | undefined
    const socket = new WebSocket(WS_URL)
    socketRef.current = socket
    socket.onopen = () => {
      if (!active) return
      setConnected(true)
      callbacksRef.current.onConnection(true)
      socket.send(JSON.stringify({ type: 'session.restore', session_id: sessionId }))
    }
    socket.onmessage = (event) => {
      try {
        callbacksRef.current.onEvent(JSON.parse(event.data) as ServerEvent)
      } catch {
        callbacksRef.current.onEvent({ type: 'assistant.error', code: 'invalid_server_event' })
      }
    }
    socket.onerror = () => socket.close()
    socket.onclose = () => {
      if (!active) return
      setConnected(false)
      callbacksRef.current.onConnection(false)
      retryTimer = window.setTimeout(() => setAttempt((value) => value + 1), 1800)
    }
    return () => {
      active = false
      if (retryTimer) window.clearTimeout(retryTimer)
      socket.close()
      if (socketRef.current === socket) socketRef.current = null
    }
  }, [sessionId, attempt])

  const sendMessage = useCallback((message: string) => {
    if (socketRef.current?.readyState !== WebSocket.OPEN) return false
    socketRef.current.send(JSON.stringify({ type: 'user.message', session_id: sessionId, message }))
    return true
  }, [sessionId])

  const cancel = useCallback(() => {
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({ type: 'assistant.cancel', session_id: sessionId }))
    }
  }, [sessionId])

  return { connected, sendMessage, cancel }
}

export function normalizeMessage(message: ChatMessage): ChatMessage {
  return { ...message, id: message.id || crypto.randomUUID() }
}
