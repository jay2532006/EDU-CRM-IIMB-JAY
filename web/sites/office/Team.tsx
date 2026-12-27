import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { call, day, message, time, type Student, type Task } from './api'
import { Bar, Blocked, Problem, Tags } from './parts'
import { Badge } from './ui/badge'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/dialog'

type Person = { id: string; name: string; load: number; capacity: number; on_shift: boolean; online: boolean; courses: string[]; at_risk: number }
type TeamView = { unassigned: Student[]; people: Person[]; late: Task[] }

/** One screen for a team lead: who has nobody, who is busy, and what is late. */
export function Team({ open }: { open: (id: string) => void }) {
  const client = useQueryClient()
  const { data, error } = useQuery({ queryKey: ['leads', 'team'], queryFn: () => call<TeamView>('/api/team') })
  const [moving, setMoving] = useState<{ id: string; name: string; from: string | null } | null>(null)
  const [busy, setBusy] = useState('')
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null)

  const post = async (student: { id: string; name: string }, path: string, body: unknown, to?: string) => {
    setBusy(student.id)
    try {
      const card = await call<Student>(`/api/students/${student.id}/${path}`, body)
      setSaid({ ok: true, text: `${student.name} is now with ${card?.counsellor ?? to}.` })
      setMoving(null)
    } catch (e) {
      setSaid({ ok: false, text: message(e) })
    }
    setBusy('')
    await client.invalidateQueries({ queryKey: ['leads'] })
  }
  const name = (id: string, text: string) => (
    <button className="cursor-pointer text-left font-semibold text-primary underline underline-offset-3" onClick={() => open(id)}>
      {text}
    </button>
  )

  if (!data) return <div className="p-5">{error ? <Problem error={error} /> : <p>Loading the team…</p>}</div>
  return (
    <div className="grid content-start gap-x-8 gap-y-6 overflow-y-auto p-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      {said && !moving && (
        <p className={`col-span-full ${said.ok ? 'done' : 'blocked'}`} role={said.ok ? 'status' : 'alert'}>
          {said.text}
        </p>
      )}
      <section aria-label="Workload">
        <h1 className="mb-2">Workload</h1>
        <table>
          <thead>
            <tr>
              <th>Counsellor</th>
              <th className="w-2/5">Open leads</th>
              <th>About to be lost</th>
            </tr>
          </thead>
          <tbody>
            {data.people.map((p) => (
              <tr key={p.id}>
                <td>
                  <span className="font-semibold">{p.name}</span>
                  <span className="block text-sm text-muted-foreground">{!p.on_shift ? 'Off shift' : p.online ? 'Signed in' : 'On shift, not signed in'}</span>
                </td>
                <td>
                  <Bar value={p.load} of={p.capacity} label={`${p.load} of ${p.capacity}`} />
                  <span className="block text-sm text-muted-foreground">{p.courses.join(', ')}</span>
                </td>
                <td>{p.at_risk ? <Badge variant="risk">{p.at_risk} at risk</Badge> : 'None'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <div className="grid content-start gap-6">
        <section aria-label="Nobody assigned">
          <h1 className="mb-2">Nobody assigned{data.unassigned.length > 0 && ` (${data.unassigned.length})`}</h1>
          {data.unassigned.length === 0 && <p>Every lead has a counsellor.</p>}
          {data.unassigned.length > 0 && (
            <table>
              <tbody>
                {data.unassigned.map((s) => (
                  <tr key={s.id}>
                    <td>
                      {name(s.id, s.name)} <Tags student={s} />
                      <span className="block text-sm text-muted-foreground">
                        {s.course}, {s.language}, from {s.source}
                      </span>
                    </td>
                    <td className="w-px whitespace-nowrap">
                      <span className="flex gap-1.5">
                        <Button size="sm" disabled={busy === s.id} onClick={() => post(s, 'allocate', {})}>
                          Best match
                        </Button>
                        <Button size="sm" variant="outline" onClick={() => setMoving({ id: s.id, name: s.name, from: null })}>
                          Choose
                        </Button>
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        <section aria-label="Late">
          <h1 className="mb-2">Late{data.late.length > 0 && ` (${data.late.length})`}</h1>
          {data.late.length === 0 && <p>Nothing is late.</p>}
          {data.late.length > 0 && (
            <table>
              <tbody>
                {data.late.map((t) => (
                  <tr key={t.id} className="shadow-[inset_4px_0_0_var(--amber)]">
                    <td>
                      {name(t.student, t.name)} <Badge variant="risk">Overdue</Badge>
                      <span className="block">
                        {t.what} {t.promised && <span className="text-muted-foreground">(promised)</span>}
                      </span>
                      <span className="block text-sm text-muted-foreground">
                        {day(t.due_at)}, {time(t.due_at)}, {t.staff}
                      </span>
                    </td>
                    <td className="w-px">
                      <Button size="sm" variant="outline" onClick={() => setMoving({ id: t.student, name: t.name, from: t.staff })}>
                        Reassign
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
      <Dialog open={!!moving} onOpenChange={(o) => !o && setMoving(null)}>
        <DialogContent>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault()
              const form = new FormData(e.currentTarget)
              const to = String(form.get('user_id'))
              if (moving) void post(moving, 'reassign', { user_id: to, reason: form.get('reason') }, data.people.find((p) => p.id === to)?.name)
            }}
          >
            <DialogHeader>
              <DialogTitle>
                {moving?.from ? 'Reassign' : 'Assign'} {moving?.name}
              </DialogTitle>
              <DialogDescription>{moving?.from ? `Now with ${moving.from}. ` : ''}The reason goes on the timeline.</DialogDescription>
            </DialogHeader>
            <label>
              Counsellor
              <select name="user_id" required defaultValue="">
                <option value="" disabled>
                  Choose a person
                </option>
                {data.people
                  .filter((p) => p.name !== moving?.from)
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}, {p.load} of {p.capacity} leads
                    </option>
                  ))}
              </select>
            </label>
            <label>
              Reason
              <input name="reason" required minLength={5} maxLength={200} autoComplete="off" />
            </label>
            {said && !said.ok && <Blocked>{said.text}</Blocked>}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setMoving(null)}>
                Cancel
              </Button>
              <Button disabled={!!busy}>{moving?.from ? 'Reassign' : 'Assign'}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  )
}
