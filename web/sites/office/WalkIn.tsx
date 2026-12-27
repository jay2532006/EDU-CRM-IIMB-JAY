import { useQuery } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { call, message } from './api'
import { Blocked } from './parts'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from './ui/dialog'
import { Textarea } from './ui/textarea'

const WAYS = { whatsapp: 'WhatsApp', call: 'Phone or voice call', sms: 'SMS', email: 'Email' }

/** The front desk types in someone who came to the office. The lead then takes the same path as every other one. */
export function WalkIn() {
  const [open, setOpen] = useState(false)
  const [minor, setMinor] = useState(false)
  const [problem, setProblem] = useState('')
  const [done, setDone] = useState('')
  const [busy, setBusy] = useState(false)
  const key = useRef(crypto.randomUUID())
  const { data } = useQuery({ queryKey: ['form'], queryFn: () => call<{ courses: string[]; languages: string[] }>('/api/public/form'), enabled: open })

  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    setBusy(true)
    setProblem('')
    try {
      const { counsellor } = await call<{ counsellor: string | null }>('/api/walkins', {
        ...Object.fromEntries(['name', 'course', 'language', 'phone', 'email', 'message'].map((f) => [f, form.get(f)])),
        key: key.current,
        consent: form.getAll('consent'),
        is_minor: minor,
        guardian_consent: form.has('guardian'),
      })
      key.current = crypto.randomUUID()
      setDone(`${form.get('name')} is saved. ${counsellor ? `Counsellor: ${counsellor}.` : 'Nobody is assigned yet. A team lead will assign them.'}`)
    } catch (error) {
      setProblem(message(error))
    }
    setBusy(false)
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o)
        setDone('')
        setProblem('')
        setMinor(false)
      }}
    >
      <DialogTrigger asChild>
        <Button size="sm">Add walk-in</Button>
      </DialogTrigger>
      <DialogContent className="max-h-[calc(100dvh-2rem)] overflow-y-auto sm:max-w-2xl">
        <DialogTitle>Add a walk-in</DialogTitle>
        <DialogDescription>The phone number and email go straight to the vault. Nobody, including you, can read them again.</DialogDescription>
        {done ? (
          <div className="grid gap-3">
            <p className="done" role="status">
              {done}
            </p>
            <Button variant="outline" onClick={() => setOpen(false)}>
              Close
            </Button>
          </div>
        ) : (
          <form className="grid grid-cols-2 gap-x-4 gap-y-3" onSubmit={save}>
            <label>
              Name
              <input name="name" required minLength={2} maxLength={80} autoComplete="off" />
            </label>
            <label>
              Course
              <select name="course" required defaultValue="">
                <option value="" disabled>
                  Choose a course
                </option>
                {data?.courses.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </select>
            </label>
            <label>
              Phone number
              <input name="phone" type="tel" maxLength={40} autoComplete="off" />
            </label>
            <label>
              Email
              <input name="email" type="email" maxLength={200} autoComplete="off" />
            </label>
            <label className="col-span-2">
              What did they ask?
              <Textarea name="message" required maxLength={1000} />
            </label>
            <label>
              Language
              <select name="language">
                {data?.languages.map((l) => (
                  <option key={l}>{l}</option>
                ))}
              </select>
            </label>
            <fieldset>
              <legend className="font-semibold">They agree to contact by</legend>
              {Object.entries(WAYS).map(([value, label]) => (
                <label key={value} className="mr-3 inline-flex items-center gap-1.5 font-normal">
                  <input type="checkbox" name="consent" value={value} className="m-0 inline w-auto" /> {label}
                </label>
              ))}
            </fieldset>
            <div className="col-span-2">
              <label className="flex items-center gap-1.5 font-normal">
                <input type="checkbox" checked={minor} onChange={(e) => setMinor(e.target.checked)} className="m-0 inline w-auto" /> Under 18
              </label>
              {minor && (
                <label className="flex items-center gap-1.5 font-normal">
                  <input type="checkbox" name="guardian" required className="m-0 inline w-auto" /> A parent or guardian agrees to this enquiry
                </label>
              )}
            </div>
            {problem && (
              <div className="col-span-2">
                <Blocked>{problem}</Blocked>
              </div>
            )}
            <Button className="col-span-2" disabled={busy}>
              {busy ? 'Saving…' : 'Save walk-in'}
            </Button>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}
