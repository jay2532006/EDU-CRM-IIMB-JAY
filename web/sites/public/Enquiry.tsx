import { useEffect, useRef, useState, type FormEvent } from 'react'
import { post, text as say } from './api'

const WAYS = [
  ['whatsapp', 'WhatsApp'],
  ['call', 'Phone or voice call'],
  ['sms', 'SMS'],
  ['email', 'Email'],
]

export function Enquiry({ onSent }: { onSent: (chat: string) => void }) {
  const [options, setOptions] = useState({ courses: [] as string[], languages: [] as string[] })
  const [minor, setMinor] = useState(false)
  const [sending, setSending] = useState(false)
  const [problem, setProblem] = useState('')
  // One key per enquiry, so tapping Send twice or trying again after a lost connection stores it once.
  const key = useRef(crypto.randomUUID())

  useEffect(() => {
    fetch('/api/public/form')
      .then((r) => (r.ok ? r.json() : Promise.reject()))
      .then(setOptions)
      .catch(() => setProblem('The form could not load. Check your connection and open the page again.'))
  }, [])

  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    const text = (name: string) => String(form.get(name) ?? '')
    if (!text('phone') && !text('email')) return setProblem('Give a phone number or an email address, so we can reply.')
    setSending(true)
    setProblem('')
    try {
      const { chat } = await post<{ chat: string }>('enquiry', {
        key: key.current,
        name: text('name'),
        course: text('course'),
        language: text('language'),
        phone: text('phone'),
        email: text('email'),
        message: text('message'),
        consent: form.getAll('consent'),
        is_minor: minor,
        guardian_consent: form.has('guardian'),
      })
      onSent(chat)
    } catch (error) {
      setProblem(say(error))
      setSending(false)
    }
  }

  return (
    <main className="page">
      <h1>Ask about admission</h1>
      <p>A counsellor will answer you in a chat on this page. Your counsellor never sees your full phone number or email.</p>
      <p className="demo">This is a hackathon demo. What you type is deleted when the demo is reset.</p>
      <form onSubmit={send}>
        <label>
          Your name
          <input name="name" autoComplete="name" required minLength={2} maxLength={80} />
        </label>
        <label>
          Course
          <select name="course" required defaultValue="">
            <option value="" disabled>
              Choose a course
            </option>
            {options.courses.map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          What would you like to know?
          <textarea name="message" rows={3} required maxLength={1000} />
        </label>
        <label>
          Phone number
          <input name="phone" type="tel" autoComplete="tel" maxLength={40} aria-describedby="either" />
        </label>
        <label>
          Email
          <input name="email" type="email" autoComplete="email" maxLength={200} aria-describedby="either" />
        </label>
        <span id="either" className="note">
          One of the two is enough.
        </span>
        <label>
          Language you prefer
          <select name="language">
            {options.languages.map((l) => (
              <option key={l}>{l}</option>
            ))}
          </select>
        </label>
        <fieldset>
          <legend>You may also contact me by</legend>
          <div className="ticks">
            {WAYS.map(([value, label]) => (
              <label key={value} className="tick">
                <input type="checkbox" name="consent" value={value} /> {label}
              </label>
            ))}
          </div>
        </fieldset>
        <div>
          <label className="tick">
            <input type="checkbox" checked={minor} onChange={(e) => setMinor(e.target.checked)} /> I am under 18
          </label>
          {minor && (
            <label className="tick">
              <input type="checkbox" name="guardian" required /> My parent or guardian agrees to this enquiry
            </label>
          )}
        </div>
        {problem && (
          <p className="blocked" role="alert">
            {problem}
          </p>
        )}
        <button disabled={sending}>{sending ? 'Sending…' : 'Send enquiry'}</button>
      </form>
    </main>
  )
}
