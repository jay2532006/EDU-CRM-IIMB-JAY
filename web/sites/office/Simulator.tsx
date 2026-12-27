import { keepPreviousData, useMutation, useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { call, type Channel, type Student } from './api'
import { tagOf, useAdapters } from './Composer'
import { CHANNEL, Problem } from './parts'
import { Badge } from './ui/badge'
import { Button } from './ui/button'
import { Textarea } from './ui/textarea'

const SAMPLES = {
  whatsapp: 'Is the hostel included in the fee?',
  sms: 'Please send me the last date to apply.',
  call: 'Missed call. No voicemail.',
  email: 'Could you tell me which documents I need for the scholarship?',
}
type Way = keyof typeof SAMPLES

/** The presenter plays the student. What is sent here arrives the way a real provider would deliver it. */
export function Simulator({ open }: { open: (id: string) => void }) {
  const { data: adapters, error: unknown } = useAdapters()
  const [name, setName] = useState('')
  const [student, setStudent] = useState<Student | null>(null)
  const [way, setWay] = useState<Way>('whatsapp')
  const [text, setText] = useState(SAMPLES.whatsapp)
  const { data } = useQuery({
    queryKey: ['leads', 'list', name, 1],
    queryFn: () => call<{ students: Student[] }>('/api/students/search', { name, page: 1 }),
    placeholderData: keepPreviousData,
  })
  const send = useMutation({ mutationFn: () => call('/api/simulator', { student_id: student!.id, channel: way, text }) })

  return (
    <div className="grid grid-cols-[minmax(0,34rem)_minmax(0,1fr)] content-start gap-8 overflow-y-auto p-5">
      <form
        className="grid content-start gap-3"
        onSubmit={(e) => {
          e.preventDefault()
          send.mutate()
        }}
      >
        <div>
          <h1>Simulator</h1>
          <p className="text-muted-foreground">Play the student. WhatsApp, SMS and phone events are made up here and arrive through the same signed route a real provider would use.</p>
        </div>
        <label>
          Find a student
          <input type="search" value={name} onChange={(e) => setName(e.target.value)} placeholder="Type a name" />
        </label>
        <ul aria-label="Matching students" className="max-h-44 overflow-y-auto border bg-card">
          {data?.students.map((s) => (
            <li key={s.id} className="border-b last:border-0">
              <button type="button" aria-pressed={s.id === student?.id} onClick={() => setStudent(s)} className="w-full cursor-pointer px-3 py-1.5 text-left hover:bg-accent aria-pressed:bg-accent aria-pressed:font-semibold">
                {s.name}, <span className="text-muted-foreground">{s.course}</span>
              </button>
            </li>
          ))}
          {data?.students.length === 0 && <li className="p-3">No student of yours has that name.</li>}
        </ul>
        <label>
          What happens
          <select
            value={way}
            onChange={(e) => {
              setWay(e.target.value as Way)
              setText(SAMPLES[e.target.value as Way])
            }}
          >
            <option value="whatsapp">The student sends a WhatsApp message</option>
            <option value="sms">The student sends an SMS</option>
            <option value="call">The student calls the office phone</option>
            <option value="email">The student sends an email</option>
          </select>
        </label>
        <label>
          {way === 'call' ? 'What the call log says' : 'Message'}
          <Textarea value={text} onChange={(e) => setText(e.target.value)} required maxLength={1000} />
        </label>
        <Problem error={send.error} />
        {send.isSuccess && student && (
          <p className="done" role="status">
            Sent. It is on the timeline of{' '}
            <button type="button" className="cursor-pointer font-semibold text-primary underline" onClick={() => open(student.id)}>
              {student.name}
            </button>
            .
          </p>
        )}
        <Button disabled={!student || !text.trim() || send.isPending}>{student ? `Send as ${student.name}` : 'Choose a student first'}</Button>
      </form>
      <section>
        <h2>What is real</h2>
        <Problem error={unknown} />
        <table className="mt-2">
          <thead>
            <tr>
              <th>Channel</th>
              <th>How it runs here</th>
              <th>State</th>
            </tr>
          </thead>
          <tbody>
            {adapters?.flatMap((a) =>
              a.channels.map((c: Channel) => (
                <tr key={a.adapter + c}>
                  <td>{a.simulated && c === 'call' ? 'Phone call' : c === 'call' ? 'Browser voice call' : CHANNEL[c].label}</td>
                  <td>
                    {a.simulated ? <Badge variant="outline">Simulated</Badge> : (tagOf([a], c) ?? 'Real')}
                    {a.note && <span className="block text-sm text-muted-foreground">{a.note}</span>}
                  </td>
                  <td>{a.ok ? 'Working' : <Badge variant="risk">Not working</Badge>}</td>
                </tr>
              )),
            )}
          </tbody>
        </table>
      </section>
    </div>
  )
}
