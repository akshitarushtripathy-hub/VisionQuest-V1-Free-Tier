import { AnimatePresence, motion } from 'framer-motion'
import { Activity, Command, LoaderCircle, Mic, MicOff, PhoneOff, Settings2, Sparkles, Waves } from 'lucide-react'
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ChatPanel } from './components/ChatPanel'
import { SettingsPanel } from './components/SettingsPanel'
import { SystemPanel } from './components/SystemPanel'
import { useVisionquestSocket, normalizeMessage } from './hooks/useVisionquestSocket'
import { useVisionquestVoice } from './hooks/useVisionquestVoice'
import { getSettings, getStatus, saveSettings } from './services/api'
import type { AppSettings, ChatMessage, OrbState, ServerEvent, SystemStatus } from './types'

const HolographicOrb = lazy(() => import('./components/HolographicOrb').then((module) => ({ default: module.HolographicOrb })))

function createSession() {
  const current = localStorage.getItem('vq-session-id')
  if (current) return current
  const next = crypto.randomUUID()
  localStorage.setItem('vq-session-id', next)
  return next
}

export default function App() {
  const [sessionId, setSessionId] = useState(createSession)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [status, setStatus] = useState<SystemStatus | null>(null)
  const [activeProvider, setActiveProvider] = useState<'groq' | 'ollama' | null>(null)
  const [settings, setSettings] = useState<AppSettings | null>(null)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [saving, setSaving] = useState(false)
  const [busy, setBusy] = useState(false)
  const [orbState, setOrbState] = useState<OrbState>('idle')
  const [toast, setToast] = useState('')
  const [liveTranscript, setLiveTranscript] = useState('')
  const voiceSessionActive = useRef(false)

  const onVoiceState = useCallback((state: OrbState) => {
    voiceSessionActive.current = state !== 'idle' && state !== 'error'
    setOrbState(state)
    if (state === 'listening') setBusy(false)
  }, [])

  const onVoiceError = useCallback((message: string) => {
    setToast(message)
    window.setTimeout(() => setToast(''), 5000)
    setOrbState('error')
  }, [])

  const onEvent = useCallback((event: ServerEvent) => {
    if (event.session_id && event.session_id !== sessionId) return
    switch (event.type) {
      case 'session.history':
        setMessages((event.messages ?? []).map(normalizeMessage))
        break
      case 'user.accepted':
        if (event.message && typeof event.message !== 'string') {
          const message = event.message
          setMessages((current) => [...current.filter((item) => item.id !== message.id), normalizeMessage(message)])
        }
        setBusy(true)
        setOrbState('thinking')
        break
      case 'assistant.thinking':
        setBusy(true)
        setOrbState('thinking')
        break
      case 'assistant.delta':
        setOrbState('speaking')
        if (event.content && event.request_id) {
          const content = event.content
          const streamId = `stream-${event.request_id}`
          setMessages((current) => {
            const streamed = current.find((item) => item.id === streamId)
            if (streamed) return current.map((item) => item.id === streamId ? { ...item, content: item.content + content } : item)
            return [...current, { id: streamId, role: 'assistant', content }]
          })
        }
        break
      case 'assistant.message':
        if (event.message && typeof event.message !== 'string') {
          const message = event.message
          setMessages((current) => [...current.filter((item) => item.id !== `stream-${event.request_id}`), normalizeMessage(message)])
        }
        break
      case 'assistant.model_changed':
        setActiveProvider(event.provider ?? null)
        break
      case 'assistant.error':
        setOrbState('error')
        setToast(typeof event.message === 'string' ? event.message : 'Something went wrong. Please try again.')
        window.setTimeout(() => setToast(''), 4500)
        break
      case 'assistant.ready':
        setBusy(false)
        if (event.cancelled) {
          setMessages((current) => current.map((item) => item.id.startsWith('stream-') ? { ...item, content: `${item.content}\n\n[Response stopped]` } : item))
        }
        setOrbState((current) => current === 'error' ? 'error' : voiceSessionActive.current ? 'listening' : 'idle')
        window.setTimeout(() => setOrbState((current) => current === 'error' ? 'error' : voiceSessionActive.current ? 'listening' : 'idle'), 2200)
        break
      case 'voice.transcript.partial':
        setLiveTranscript(event.final ? '' : (event.text ?? ''))
        break
      case 'voice.state':
        if (event.state === 'idle' || event.state === 'listening' || event.state === 'thinking' || event.state === 'speaking' || event.state === 'error') setOrbState(event.state)
        break
      case 'voice.error':
        setOrbState('error')
        setToast(typeof event.message === 'string' ? event.message : 'The voice service encountered an error.')
        window.setTimeout(() => setToast(''), 5000)
        break
      case 'system.status':
        if (event.providers) setStatus((current) => ({
          backend: event.backend ?? 'online',
          preferred_provider: event.preferred_provider ?? current?.preferred_provider ?? 'auto',
          fallback_enabled: event.fallback_enabled ?? current?.fallback_enabled ?? true,
          providers: event.providers!,
        }))
        break
    }
  }, [sessionId])

  const { connected, sendMessage, cancel } = useVisionquestSocket(sessionId, { onEvent, onConnection: () => undefined })
  const voice = useVisionquestVoice(sessionId, { onEvent, onState: onVoiceState, onError: onVoiceError })
  useEffect(() => {
    let mounted = true
    const load = async () => {
      try {
        const [nextStatus, nextSettings] = await Promise.all([getStatus(), getSettings()])
        if (mounted) { setStatus(nextStatus); setSettings(nextSettings) }
      } catch { if (mounted) setStatus(null) }
    }
    void load()
    const poll = window.setInterval(() => { void getStatus().then((value) => mounted && setStatus(value)).catch(() => mounted && setStatus(null)) }, 6000)
    return () => { mounted = false; window.clearInterval(poll) }
  }, [])

  const onSend = useCallback((text: string) => {
    if (!sendMessage(text)) {
      setToast('The local core is reconnecting. Try sending again in a moment.')
      window.setTimeout(() => setToast(''), 3500)
      return
    }
  }, [sendMessage])

  const onNewSession = useCallback(() => {
    cancel()
    voice.disconnect()
    const next = crypto.randomUUID()
    localStorage.setItem('vq-session-id', next)
    setMessages([])
    setBusy(false)
    setOrbState('idle')
    setActiveProvider(null)
    setLiveTranscript('')
    setSessionId(next)
  }, [cancel, voice.disconnect])

  const onStartVoice = useCallback(() => {
    if (busy) cancel()
    setLiveTranscript('')
    void voice.start()
  }, [busy, cancel, voice.start])

  const onSave = async (next: Partial<AppSettings>) => {
    setSaving(true)
    try {
      const value = await saveSettings(next)
      setSettings(value)
      setStatus((current) => current ? { ...current, preferred_provider: value.preferred_provider, fallback_enabled: value.fallback_enabled } : current)
    } catch (error) {
      setToast(error instanceof Error ? error.message : 'Settings could not be saved.')
      window.setTimeout(() => setToast(''), 3500)
      throw error
    } finally { setSaving(false) }
  }

  const clock = useMemo(() => new Date().toLocaleDateString([], { weekday: 'short', month: 'short', day: '2-digit' }).toUpperCase(), [])

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="brand"><div className="brand-glyph"><span /><span /><span /></div><div className="brand-wordmark"><span>VISIONQUEST</span><small>PERSONAL INTELLIGENCE · 01</small></div></div>
        <div className="topbar-center"><span className="live-dot" /><span>CORE {connected ? 'ONLINE' : 'CONNECTING'}</span><i /> <span>{clock}</span></div>
        <div className="topbar-actions"><div className="latency-chip"><Activity size={13} /><span>LOCAL SESSION</span></div><button className="settings-trigger" aria-label="Settings" onClick={() => setSettingsOpen(true)}><Settings2 size={15} /><span>Settings</span></button></div>
      </header>

      <div className="workspace">
        <SystemPanel status={status} connected={connected} activeProvider={activeProvider} />
        <section className="core-column">
          <div className="core-kicker"><span>VQ / CORE INTERFACE</span><i /><span>BUILD 0.1.0</span></div>
          <motion.div className="core-visual" initial={{ opacity: 0, scale: 0.96 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.65, ease: 'easeOut' }}>
            <Suspense fallback={<div className={`orb-stage orb-stage--${orbState}`}><div className="orb-aura" /><div className="orb-fallback" /></div>}><HolographicOrb state={orbState} audioLevel={voice.audioLevel} /></Suspense>
            <div className="orbit-readout orbit-readout--top"><span>NEURAL FIELD</span><b>ACTIVE</b></div>
            <div className="orbit-readout orbit-readout--left"><span>RESPONSE MODE</span><b>{orbState.toUpperCase()}</b></div>
            <div className="orbit-readout orbit-readout--right"><span>PROVIDER</span><b>{status?.preferred_provider?.toUpperCase() ?? 'AUTO'}</b></div>
          </motion.div>
          <div className="core-title"><div className="core-title-icon"><Sparkles size={16} /></div><div><h1>Here with you.</h1><p>Your ideas, in clearer focus.</p></div></div>
          <div className="core-state"><span className={`state-led state-led--${orbState}`} /><span>{orbState === 'listening' ? 'LISTENING FOR YOUR VOICE' : orbState === 'thinking' ? 'PROCESSING YOUR THOUGHT' : orbState === 'speaking' ? 'SPEAKING RESPONSE' : orbState === 'error' ? 'CHECK VOICE OR PROVIDER SETUP' : 'READY WHEN YOU ARE'}</span><i /><Waves size={15} /></div>
          {liveTranscript && <div className="voice-live-transcript"><span>LIVE TRANSCRIPTION</span><p>{liveTranscript}</p></div>}
          <div className="voice-controls" aria-label="Voice session controls">
            {!voice.connected ? <button className="voice-button voice-button--start" onClick={onStartVoice} disabled={voice.starting}>
              {voice.starting ? <LoaderCircle size={15} className="spin" /> : <Mic size={15} />}
              {voice.starting ? 'Starting…' : 'Start voice'}
            </button> : <>
              <button className="voice-button" onClick={voice.toggleMute}>
                {voice.muted ? <MicOff size={15} /> : <Mic size={15} />}
                {voice.muted ? 'Unmute' : 'Mute'}
              </button>
              <button className="voice-button voice-button--disconnect" onClick={voice.disconnect}><PhoneOff size={15} /> Disconnect</button>
            </>}
            <span className="voice-privacy">Microphone starts only after you choose Start voice.</span>
          </div>
          <div className="core-foot"><span><Command size={11} /> CREDENTIALS STAY SERVER-SIDE</span><span>02 — VOICE</span></div>
        </section>
        <ChatPanel messages={messages} connected={connected} busy={busy} onSend={onSend} onCancel={cancel} onNewSession={onNewSession} />
      </div>

      <footer className="bottom-bar"><span>VISIONQUEST <b>·</b> A QUIETER KIND OF INTELLIGENCE</span><span>STAGE 01 <i /> CORE + HOLOGRAPHIC HUD</span><span>LOCAL CONFIGURATION <i /> <LoaderCircle size={11} /></span></footer>
      <SettingsPanel open={settingsOpen} settings={settings} saving={saving} onClose={() => setSettingsOpen(false)} onSave={onSave} />
      <AnimatePresence>{toast && <motion.div className="toast-message" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>{toast}</motion.div>}</AnimatePresence>
    </main>
  )
}
