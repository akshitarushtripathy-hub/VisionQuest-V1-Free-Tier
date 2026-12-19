import { useCallback, useEffect, useRef, useState } from 'react'
import { VOICE_WS_URL } from '../services/api'
import type { ServerEvent } from '../types'

type VoiceUiState = 'idle' | 'listening' | 'thinking' | 'speaking' | 'error'
type VoiceCallbacks = {
  onEvent: (event: ServerEvent) => void
  onState: (state: VoiceUiState) => void
  onError: (message: string) => void
}

const PCM_WORKLET = `
class VisionQuestPcm16 extends AudioWorkletProcessor {
  constructor() {
    super()
    this.phase = 0
    this.samples = []
    this.targetRate = 16000
    this.chunkSize = 320
  }
  process(inputs, outputs) {
    const channel = inputs[0] && inputs[0][0]
    const output = outputs[0] && outputs[0][0]
    if (output) output.fill(0)
    if (!channel) return true
    const ratio = this.targetRate / sampleRate
    for (let i = 0; i < channel.length; i += 1) {
      this.phase += ratio
      if (this.phase >= 1) {
        this.phase -= 1
        this.samples.push(Math.max(-1, Math.min(1, channel[i])))
      }
      if (this.samples.length === this.chunkSize) {
        const pcm = new Int16Array(this.chunkSize)
        for (let j = 0; j < this.chunkSize; j += 1) {
          const value = this.samples[j]
          pcm[j] = value < 0 ? value * 32768 : value * 32767
        }
        this.port.postMessage(pcm.buffer, [pcm.buffer])
        this.samples = []
      }
    }
    return true
  }
}
registerProcessor('visionquest-pcm16', VisionQuestPcm16)
`

function microphoneError(error: unknown) {
  const name = error instanceof DOMException ? error.name : ''
  if (name === 'NotAllowedError' || name === 'SecurityError') return 'Microphone access was denied. Allow microphone access for this local page and try again.'
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') return 'No microphone was found. Connect a microphone and try again.'
  if (name === 'NotReadableError' || name === 'TrackStartError') return 'The microphone is busy or unavailable to the browser.'
  if (name === 'OverconstrainedError') return 'The selected microphone does not support the requested audio settings.'
  return error instanceof Error ? error.message : 'The microphone could not be started.'
}

export function useVisionquestVoice(sessionId: string, callbacks: VoiceCallbacks) {
  const callbacksRef = useRef(callbacks)
  const socketRef = useRef<WebSocket | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const audioContextRef = useRef<AudioContext | null>(null)
  const sourceRef = useRef<MediaStreamAudioSourceNode | null>(null)
  const workletRef = useRef<AudioWorkletNode | null>(null)
  const analyserRef = useRef<AnalyserNode | null>(null)
  const playbackSourcesRef = useRef<Set<AudioBufferSourceNode>>(new Set())
  const nextPlaybackTimeRef = useRef(0)
  const animationRef = useRef<number | null>(null)
  const closingRef = useRef(false)
  const stateRef = useRef<VoiceUiState>('idle')
  const [connected, setConnected] = useState(false)
  const [starting, setStarting] = useState(false)
  const [muted, setMuted] = useState(false)
  const [audioLevel, setAudioLevel] = useState(0)
  callbacksRef.current = callbacks

  const setState = useCallback((state: VoiceUiState) => {
    stateRef.current = state
    callbacksRef.current.onState(state)
  }, [])

  const stopPlayback = useCallback(() => {
    playbackSourcesRef.current.forEach((source) => {
      try { source.stop() } catch { /* a source can finish between events */ }
      source.disconnect()
    })
    playbackSourcesRef.current.clear()
    nextPlaybackTimeRef.current = 0
  }, [])

  const releaseAudio = useCallback(() => {
    if (animationRef.current !== null) cancelAnimationFrame(animationRef.current)
    animationRef.current = null
    stopPlayback()
    workletRef.current?.disconnect()
    sourceRef.current?.disconnect()
    analyserRef.current?.disconnect()
    workletRef.current = null
    sourceRef.current = null
    analyserRef.current = null
    streamRef.current?.getTracks().forEach((track) => track.stop())
    streamRef.current = null
    const context = audioContextRef.current
    audioContextRef.current = null
    if (context && context.state !== 'closed') void context.close()
    setAudioLevel(0)
  }, [stopPlayback])

  const disconnect = useCallback(() => {
    closingRef.current = true
    const socket = socketRef.current
    socketRef.current = null
    if (socket && socket.readyState < WebSocket.CLOSING) {
      try { socket.send(JSON.stringify({ type: 'voice.disconnect' })) } catch { /* socket may be gone */ }
      socket.close(1000, 'Voice session ended')
    }
    releaseAudio()
    setConnected(false)
    setStarting(false)
    setMuted(false)
    setState('idle')
  }, [releaseAudio, setState])

  const start = useCallback(async () => {
    if (starting || connected) return
    setStarting(true)
    closingRef.current = false
    setState('listening')
    try {
      if (!navigator.mediaDevices?.getUserMedia || !window.isSecureContext) {
        throw new Error('Microphone capture requires a secure local page. Open VisionQuest on localhost.')
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      })
      streamRef.current = stream
      const audioContext = new AudioContext()
      audioContextRef.current = audioContext
      await audioContext.resume()
      const workletBlob = new Blob([PCM_WORKLET], { type: 'text/javascript' })
      const workletUrl = URL.createObjectURL(workletBlob)
      try {
        await audioContext.audioWorklet.addModule(workletUrl)
      } finally {
        URL.revokeObjectURL(workletUrl)
      }
      const source = audioContext.createMediaStreamSource(stream)
      const analyser = audioContext.createAnalyser()
      analyser.fftSize = 256
      const worklet = new AudioWorkletNode(audioContext, 'visionquest-pcm16', {
        numberOfInputs: 1,
        numberOfOutputs: 1,
        outputChannelCount: [1],
      })
      const silentGain = audioContext.createGain()
      silentGain.gain.value = 0
      source.connect(analyser)
      source.connect(worklet)
      worklet.connect(silentGain)
      silentGain.connect(audioContext.destination)
      sourceRef.current = source
      analyserRef.current = analyser
      workletRef.current = worklet
      const waveform = new Uint8Array(analyser.fftSize)
      const sampleLevel = () => {
        if (!analyserRef.current) return
        analyserRef.current.getByteTimeDomainData(waveform)
        let energy = 0
        for (const sample of waveform) {
          const normalized = (sample - 128) / 128
          energy += normalized * normalized
        }
        setAudioLevel(Math.min(1, Math.sqrt(energy / waveform.length) * 5))
        animationRef.current = requestAnimationFrame(sampleLevel)
      }
      sampleLevel()

      const url = `${VOICE_WS_URL}?session_id=${encodeURIComponent(sessionId)}`
      const socket = new WebSocket(url)
      socket.binaryType = 'arraybuffer'
      socketRef.current = socket
      worklet.port.onmessage = (event: MessageEvent<ArrayBuffer>) => {
        if (socket.readyState === WebSocket.OPEN && !muted) socket.send(event.data)
      }
      socket.onopen = () => {
        if (socket !== socketRef.current) return
        setConnected(true)
        setStarting(false)
        socket.send(JSON.stringify({ type: 'voice.start' }))
        setState('listening')
      }
      socket.onmessage = (event) => {
        if (typeof event.data === 'string') {
          try {
            const message = JSON.parse(event.data) as Record<string, unknown>
            if (message.type === 'voice.interrupted') {
              stopPlayback()
              setState('listening')
            } else if (message.type === 'voice.state') {
              const next = message.state
              if (next === 'idle' || next === 'listening' || next === 'thinking' || next === 'speaking' || next === 'error') setState(next)
            } else if (message.type === 'voice.error') {
              const errorText = typeof message.message === 'string' ? message.message : 'The voice service returned an error.'
              callbacksRef.current.onEvent(message as ServerEvent)
              callbacksRef.current.onError(errorText)
              setState('error')
              releaseAudio()
              setConnected(false)
            } else {
              callbacksRef.current.onEvent(message as ServerEvent)
            }
          } catch {
            callbacksRef.current.onError('The voice server sent an unreadable event.')
            setState('error')
          }
          return
        }
        const data = event.data as ArrayBuffer
        const context = audioContextRef.current
        if (!context || data.byteLength < 2) return
        const pcm = new Int16Array(data, 0, Math.floor(data.byteLength / 2))
        const buffer = context.createBuffer(1, pcm.length, 24000)
        const samples = buffer.getChannelData(0)
        let energy = 0
        for (let i = 0; i < pcm.length; i += 1) {
          samples[i] = pcm[i] / (pcm[i] < 0 ? 32768 : 32767)
          energy += samples[i] * samples[i]
        }
        if (stateRef.current === 'speaking') setAudioLevel(Math.min(1, Math.sqrt(energy / pcm.length) * 5))
        const sourceNode = context.createBufferSource()
        sourceNode.buffer = buffer
        sourceNode.connect(context.destination)
        const startAt = Math.max(context.currentTime + 0.025, nextPlaybackTimeRef.current)
        sourceNode.start(startAt)
        nextPlaybackTimeRef.current = startAt + buffer.duration
        playbackSourcesRef.current.add(sourceNode)
        sourceNode.onended = () => {
          playbackSourcesRef.current.delete(sourceNode)
          sourceNode.disconnect()
        }
      }
      socket.onerror = () => {
        if (socketRef.current === socket) callbacksRef.current.onError('The voice connection failed. Check that the V2 backend is running.')
      }
      socket.onclose = () => {
        if (socketRef.current !== socket) return
        socketRef.current = null
        setConnected(false)
        setStarting(false)
        releaseAudio()
        if (!closingRef.current) {
          setState('error')
          callbacksRef.current.onError('The voice session disconnected. Check the backend log and provider settings.')
        } else {
          setState('idle')
        }
      }
    } catch (error) {
      releaseAudio()
      setStarting(false)
      setConnected(false)
      setState('error')
      callbacksRef.current.onError(microphoneError(error))
    }
  }, [connected, muted, releaseAudio, sessionId, setState, starting, stopPlayback])

  const toggleMute = useCallback(() => {
    const nextMuted = !muted
    streamRef.current?.getAudioTracks().forEach((track) => { track.enabled = !nextMuted })
    const socket = socketRef.current
    if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ type: nextMuted ? 'voice.mute' : 'voice.unmute' }))
    setMuted(nextMuted)
  }, [muted])

  useEffect(() => () => {
    closingRef.current = true
    socketRef.current?.close(1000, 'Voice component closed')
    releaseAudio()
  }, [releaseAudio])

  return { connected, starting, muted, audioLevel, start, disconnect, toggleMute }
}
