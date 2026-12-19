import { Activity, Cpu, Database, Globe2, HardDrive, ShieldCheck, Wifi, WifiOff } from 'lucide-react'
import type { SystemStatus } from '../types'

interface Props { status: SystemStatus | null; connected: boolean; activeProvider: 'groq' | 'ollama' | null }

export function SystemPanel({ status, connected, activeProvider }: Props) {
  const ollama = status?.providers.ollama
  const groq = status?.providers.groq
  const connectionText = connected ? 'CONNECTED' : 'RECONNECTING'
  return (
    <aside className="system-column">
      <section className="glass-panel system-panel">
        <header className="panel-heading"><div><span className="eyebrow">CORE TELEMETRY</span><h2>System status</h2></div><Activity size={17} className="heading-icon" /></header>
        <div className="telemetry-list">
          <StatusRow icon={connected ? Wifi : WifiOff} label="Desktop link" value={connectionText} good={connected} />
          <StatusRow icon={Cpu} label="Local inference" value={!ollama?.available ? 'OFFLINE' : ollama.model_installed ? 'READY' : 'MODEL MISSING'} good={!!ollama?.available && !!ollama.model_installed} warn={!!ollama?.available && !ollama.model_installed} />
          <StatusRow icon={Globe2} label="Groq cloud" value={!groq?.configured ? 'NOT CONFIGURED' : groq.available ? 'READY' : 'UNREACHABLE'} good={!!groq?.available} warn={!!groq?.configured && !groq.available} />
          <StatusRow icon={Database} label="Session memory" value="RAM · CURRENT SESSION" />
        </div>
        <div className="panel-divider" />
        <div className="security-note"><ShieldCheck size={14} /><span>LOOPBACK CORE <small>Backend bound to this device</small></span><i /></div>
      </section>
      <section className="glass-panel active-route-panel">
        <span className="eyebrow">ACTIVE ROUTE</span>
        <div className="route-provider"><span className={`route-dot ${(activeProvider ?? status?.preferred_provider) === 'ollama' ? 'route-dot--local' : ''}`} /><div><strong>{routeLabel(status, activeProvider)}</strong><small>{routeModel(status, activeProvider)}</small></div></div>
        <div className="route-foot"><span>FALLBACK</span><span>{status?.fallback_enabled ? 'ENABLED' : 'DISABLED'}</span></div>
      </section>
      <div className="system-footnote"><HardDrive size={12} /><span>LIGHTWEIGHT RENDER MODE</span></div>
    </aside>
  )
}

function StatusRow({ icon: Icon, label, value, good, warn }: { icon: typeof Wifi; label: string; value: string; good?: boolean; warn?: boolean }) {
  return <div className="status-row"><Icon size={15} /><span className="status-label">{label}</span><span className={`status-value ${good ? 'is-good' : ''} ${warn ? 'is-warn' : ''}`}>{value}</span></div>
}

function routeLabel(status: SystemStatus | null, activeProvider: 'groq' | 'ollama' | null) {
  if (!status) return 'Waiting for core'
  if (activeProvider) return activeProvider === 'ollama' ? 'Ollama · local' : 'Groq · cloud'
  if (status.preferred_provider === 'auto') return 'Automatic routing'
  return status.preferred_provider === 'ollama' ? 'Ollama · local' : 'Groq · cloud'
}

function routeModel(status: SystemStatus | null, activeProvider: 'groq' | 'ollama' | null) {
  if (!status) return 'Status unavailable'
  if (activeProvider) return status.providers[activeProvider].model
  const provider = status.preferred_provider === 'ollama' ? status.providers.ollama : status.providers.groq
  return status.preferred_provider === 'auto' ? `${status.providers.groq.available ? 'Cloud first' : 'Local first'} · fallback ${status.fallback_enabled ? 'on' : 'off'}` : provider.model
}
