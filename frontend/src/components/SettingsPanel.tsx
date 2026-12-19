import { AnimatePresence, motion } from 'framer-motion'
import { Check, KeyRound, RotateCcw, Save, X } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import type { AppSettings } from '../types'

interface Props { open: boolean; settings: AppSettings | null; saving: boolean; onClose: () => void; onSave: (settings: Partial<AppSettings>) => Promise<void> }

export function SettingsPanel({ open, settings, saving, onClose, onSave }: Props) {
  const [draft, setDraft] = useState<AppSettings | null>(settings)
  const [saved, setSaved] = useState(false)
  useEffect(() => { if (settings) setDraft(settings) }, [settings])
  useEffect(() => { if (saved) { const timer = window.setTimeout(() => setSaved(false), 1800); return () => window.clearTimeout(timer) } }, [saved])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!draft) return
    try {
      await onSave(draft)
      setSaved(true)
    } catch {
      // The parent displays the backend validation or connection error.
    }
  }
  const update = <K extends keyof AppSettings>(key: K, value: AppSettings[K]) => setDraft((current) => current ? { ...current, [key]: value } : current)

  return (
    <AnimatePresence>
      {open && <>
        <motion.button className="settings-scrim" aria-label="Close settings" onClick={onClose} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} />
        <motion.aside className="settings-drawer" initial={{ x: '100%' }} animate={{ x: 0 }} exit={{ x: '100%' }} transition={{ type: 'spring', damping: 30, stiffness: 280 }}>
          <header className="drawer-heading"><div><span className="eyebrow">PREFERENCES</span><h2>Core settings</h2></div><button className="icon-button" onClick={onClose} aria-label="Close settings"><X size={17} /></button></header>
          <p className="drawer-intro">Choose how your assistant connects. Changes are saved on this device.</p>
          <form onSubmit={submit}>
            <label className="form-field"><span>Preferred provider</span><select value={draft?.preferred_provider ?? 'auto'} onChange={(event) => update('preferred_provider', event.target.value as AppSettings['preferred_provider'])}><option value="auto">Automatic · cloud first when configured</option><option value="ollama">Ollama · local first</option><option value="groq">Groq · cloud first</option></select></label>
            <label className="toggle-row"><span><strong>Fallback routing</strong><small>Try the other provider if the first is unavailable</small></span><input type="checkbox" checked={draft?.fallback_enabled ?? true} onChange={(event) => update('fallback_enabled', event.target.checked)} /><i /></label>
            <div className="settings-section"><span className="eyebrow">GROQ CLOUD</span><label className="form-field"><span>Model ID</span><input value={draft?.groq_model ?? ''} onChange={(event) => update('groq_model', event.target.value)} maxLength={160} /></label><label className="form-field"><span>API base URL</span><input value={draft?.groq_base_url ?? ''} onChange={(event) => update('groq_base_url', event.target.value)} /></label><div className="secret-note"><KeyRound size={14} /><span>The key stays on the backend. Groq receives prompts over HTTPS when selected.</span></div></div>
            <div className="settings-section"><span className="eyebrow">LOCAL OLLAMA</span><label className="form-field"><span>Model tag</span><input value={draft?.ollama_model ?? ''} onChange={(event) => update('ollama_model', event.target.value)} maxLength={160} /></label><label className="form-field"><span>Ollama URL</span><input value={draft?.ollama_base_url ?? ''} onChange={(event) => update('ollama_base_url', event.target.value)} /></label><p className="field-hint">Download a model separately with <code>ollama pull llama3.2:3b</code>.</p></div>
            <div className="settings-section range-section"><label className="form-field"><span>Creativity <b>{draft?.temperature.toFixed(2)}</b></span><input type="range" min="0" max="2" step="0.05" value={draft?.temperature ?? 0.65} onChange={(event) => update('temperature', Number(event.target.value))} /></label><label className="form-field"><span>Response length <b>{draft?.max_tokens} tokens</b></span><input type="range" min="128" max="4096" step="128" value={draft?.max_tokens ?? 1024} onChange={(event) => update('max_tokens', Number(event.target.value))} /></label></div>
            <div className="drawer-actions"><button className="quiet-button" type="button" onClick={() => settings && setDraft(settings)}><RotateCcw size={14} /> Reset</button><button className="primary-button" type="submit" disabled={!draft || saving}>{saved ? <Check size={15} /> : <Save size={15} />}{saving ? 'Saving…' : saved ? 'Saved' : 'Save settings'}</button></div>
          </form>
        </motion.aside>
      </>}
    </AnimatePresence>
  )
}
