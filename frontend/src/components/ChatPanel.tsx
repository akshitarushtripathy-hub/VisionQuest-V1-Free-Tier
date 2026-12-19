import { AnimatePresence, motion } from 'framer-motion'
import { ArrowUp, AudioLines, CircleStop, LoaderCircle, Plus, Sparkles, WifiOff } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import type { ChatMessage } from '../types'

interface Props {
  messages: ChatMessage[]
  connected: boolean
  busy: boolean
  onSend: (text: string) => void
  onCancel: () => void
  onNewSession: () => void
}

const timeLabel = (iso?: string) => {
  if (!iso) return 'NOW'
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

export function ChatPanel({ messages, connected, busy, onSend, onCancel, onNewSession }: Props) {
  const [draft, setDraft] = useState('')
  const listRef = useRef<HTMLDivElement>(null)
  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages, busy])

  const submit = (event?: FormEvent) => {
    event?.preventDefault()
    if (!draft.trim() || !connected || busy) return
    onSend(draft.trim())
    setDraft('')
  }
  const keySubmit = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); submit() }
  }

  return (
    <section className="chat-panel glass-panel">
      <header className="panel-heading chat-heading">
        <div><span className="eyebrow">LIVE SESSION</span><h2>Conversation</h2></div>
        <button className="icon-button" onClick={onNewSession} aria-label="Start new conversation" title="New conversation"><Plus size={17} /></button>
      </header>
      <div className="conversation-stream" ref={listRef}>
        {messages.length === 0 && (
          <motion.div className="conversation-empty" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }}>
            <div className="empty-mark"><Sparkles size={18} /></div>
            <p className="empty-title">A little more clarity.</p>
            <p className="empty-copy">Start with a question, a thought, or something you want to work through.</p>
            <div className="suggestion-row"><button onClick={() => setDraft('Help me think through an idea…')}>Think through an idea <span>↗</span></button><button onClick={() => setDraft('Give me a quick briefing on…')}>Get a quick briefing <span>↗</span></button></div>
          </motion.div>
        )}
        <AnimatePresence initial={false}>
          {messages.map((message) => (
            <motion.article key={message.id} className={`message message--${message.role}`} initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}>
              <div className="message-meta"><span className="message-author">{message.role === 'user' ? 'YOU' : 'VQ'}</span><span>{timeLabel(message.created_at)}</span>{message.provider && <span className="message-source">{message.provider.toUpperCase()}</span>}</div>
              <p>{message.content}</p>
            </motion.article>
          ))}
        </AnimatePresence>
        {busy && messages.at(-1)?.role === 'user' && <div className="thinking-line"><LoaderCircle size={13} className="spin" /> <span>Thinking through it</span><i /><i /><i /></div>}
      </div>
      <div className="composer-wrap">
        {!connected && <div className="connection-note"><WifiOff size={12} /> Reconnecting to your local core…</div>}
        <form className="composer" onSubmit={submit}>
          <textarea value={draft} onChange={(event) => setDraft(event.target.value)} onKeyDown={keySubmit} placeholder={connected ? 'Message VisionQuest…' : 'Waiting for local connection…'} rows={1} maxLength={4000} disabled={!connected} aria-label="Message VisionQuest" />
          {busy ? <button className="send-button stop-button" type="button" onClick={onCancel} title="Stop response"><CircleStop size={17} /></button> : <button className="send-button" type="submit" disabled={!draft.trim() || !connected} title="Send message"><ArrowUp size={18} /></button>}
        </form>
        <div className="composer-footer"><span><AudioLines size={12} /> TEXT MODE <b>·</b> VOICE MODE READY</span><span>ENTER TO SEND</span></div>
      </div>
    </section>
  )
}
