import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import type { Session } from '../CallRoom'
import { post, Problem, text } from './api'
import { Room } from './Join'

type Message = { id: string; at: string; from: string | null; text: string; call: { id: string; kind: 'call' | 'video'; open: boolean } | null }
const time = (iso: string) => new Date(iso).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' })

export function Chat({ token, onGone }: { token: string; onGone: () => void }) {
  const [messages, setMessages] = useState<Message[]>([])
  const [problem, setProblem] = useState('')
  const [session, setSession] = useState<Session | null>(null)
  const [draft, setDraft] = useState('')
  const [sending, setSending] = useState(false)
  // One key per text, so trying again after a lost connection stores it once.
  const key = useRef(crypto.randomUUID())
  const end = useRef<HTMLDivElement>(null)

  // Answers can arrive out of order on a weak signal. One that was asked for earlier must not replace a newer one.
  const asked = useRef(0)
  const shown = useRef(0)
  const fetchChat = useCallback(
    async (body: object = {}) => {
      const mine = ++asked.current
      const d = await post<{ messages: Message[] }>('chat', { token, ...body })
      if (mine < shown.current) return
      shown.current = mine
      setMessages(d.messages)
      setProblem('')
    },
    [token],
  )
  const read = useCallback(() => fetchChat().catch((e) => (e instanceof Problem && e.status === 404 ? onGone() : setProblem(text(e)))), [fetchChat, onGone])

  // The live connection says "read again". Reading every few seconds covers networks that block it, and a slower check covers a connection that died quietly.
  useEffect(() => {
    let socket: WebSocket
    let live = false
    let closed = false
    let ticks = 0
    const connect = () => {
      socket = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/public/chat/live`)
      socket.onopen = () => socket.send(token)
      socket.onmessage = () => {
        live = true
        void read()
      }
      socket.onclose = () => {
        live = false
        if (!closed) setTimeout(() => !closed && connect(), 5000)
      }
    }
    void read()
    connect()
    const poll = setInterval(() => (!live || ++ticks % 4 === 0) && void read(), 4000)
    // Phones pause a page in the background. Catch up when it is opened again.
    const back = () => document.visibilityState === 'visible' && void read()
    document.addEventListener('visibilitychange', back)
    return () => {
      closed = true
      clearInterval(poll)
      document.removeEventListener('visibilitychange', back)
      socket.close()
    }
  }, [read, token])

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' }) // Braces matter: newer browsers return a promise here.
  }, [messages.length])

  async function send(e: FormEvent) {
    e.preventDefault()
    if (!draft.trim()) return
    setSending(true)
    setDraft('') // The next message can be typed while this one is on its way. A failed one comes back.
    try {
      await fetchChat({ text: draft, key: key.current })
    } catch (error) {
      setDraft((typed) => typed || draft)
      setProblem(text(error))
    }
    setSending(false)
  }

  const join = (id: string) => post<Session>('chat/join', { token, call_id: id }).then(setSession, (e) => setProblem(text(e)))

  if (session)
    return (
      <Room
        session={session}
        onLeave={() => {
          setSession(null)
          void read()
        }}
      />
    )
  const invitation = messages.findLast((m) => m.call?.open)
  return (
    <main className="chat">
      <header>
        <h1>Chat with admissions</h1>
        <p>Your counsellor sees your number and email only in hidden form. Demo: this chat is deleted when the demo is reset.</p>
      </header>
      <ol aria-label="Messages" aria-live="polite">
        {messages.map((m) => (
          <li key={m.id} className={m.from ? 'theirs' : 'mine'}>
            <p>{m.text}</p>
            <small>
              {m.from ?? 'You'}, {time(m.at)}
            </small>
          </li>
        ))}
        {messages.length > 0 && !messages.some((m) => m.from) && <li className="wait">Your enquiry is with a counsellor. The reply will appear here.</li>}
        <div ref={end} />
      </ol>
      {invitation?.call && (
        <div className="invite">
          <p>
            <strong>{invitation.from}</strong> invites you to a {invitation.call.kind === 'video' ? 'video' : 'voice'} call.
          </p>
          <button onClick={() => join(invitation.call!.id)}>Join call</button>
        </div>
      )}
      {problem && (
        <p className="blocked" role="alert">
          {problem}
        </p>
      )}
      <form onSubmit={send}>
        <input aria-label="Your message" placeholder="Write a message" value={draft} onChange={(e) => {
            setDraft(e.target.value)
            key.current = crypto.randomUUID()
          }} maxLength={1000} autoComplete="off" />
        <button disabled={sending || !draft.trim()}>Send</button>
      </form>
    </main>
  )
}
