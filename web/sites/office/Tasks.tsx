import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { call, day, fromField, message, time, toField, type Me, type Task } from './api'
import { cn } from './lib/utils'
import { Blocked, Problem } from './parts'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

type Submit = (e: FormEvent<HTMLFormElement>, body: { what: string; due_at: string }) => void

/** The person confirms or changes what the program suggests. A time that has passed is left empty. */
export function TaskForm({ what, due, onSubmit, onCancel }: { what: string; due: string | null; onSubmit: Submit; onCancel: () => void }) {
  return (
    <form
      className="mt-1 grid gap-2 border bg-card p-2"
      onSubmit={(e) => {
        const form = new FormData(e.currentTarget)
        onSubmit(e, { what: String(form.get('what')), due_at: fromField(form.get('due')) })
      }}
    >
      <label>
        Task
        <input name="what" defaultValue={what} required minLength={2} maxLength={200} autoComplete="off" />
      </label>
      <label>
        When
        <input name="due" type="datetime-local" defaultValue={due && new Date(due) > new Date() ? toField(due) : ''} required />
      </label>
      <div className="flex gap-2">
        <Button size="sm">Save task</Button>
        <Button size="sm" type="button" variant="outline" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </form>
  )
}

/** Done, or moved to another time. Used on the record and in the list of follow-ups. */
export function TaskActions({ student, task, onProblem }: { student: string; task: { id: string; due_at: string }; onProblem: (text: string) => void }) {
  const client = useQueryClient()
  const [moving, setMoving] = useState(false)
  const change = async (body: { due_at?: string }) => {
    try {
      await call(`/api/students/${student}/followups/${task.id}`, body)
      setMoving(false)
      onProblem('')
    } catch (e) {
      onProblem(message(e))
    }
    await client.invalidateQueries({ queryKey: ['leads'] })
  }
  if (moving)
    return (
      <form
        className="flex flex-wrap items-center gap-1.5"
        onSubmit={(e) => {
          e.preventDefault()
          void change({ due_at: fromField(new FormData(e.currentTarget).get('due')) })
        }}
      >
        <input name="due" type="datetime-local" aria-label="New time" defaultValue={new Date(task.due_at) > new Date() ? toField(task.due_at) : ''} required className="w-auto py-0.5" />
        <Button size="xs">Move</Button>
        <Button size="xs" type="button" variant="outline" onClick={() => setMoving(false)}>
          Cancel
        </Button>
      </form>
    )
  return (
    <span className="flex gap-1.5">
      <Button size="xs" variant="outline" onClick={() => change({})}>
        Done
      </Button>
      <Button size="xs" variant="outline" onClick={() => setMoving(true)}>
        Move
      </Button>
    </span>
  )
}

export const useTasks = (page: number) =>
  useQuery({ queryKey: ['leads', 'followups', page], queryFn: () => call<{ items: Task[]; total: number; overdue: number; page: number; pages: number }>(`/api/followups?page=${page}`) })

export function TaskTable({ tasks, me, open }: { tasks: Task[]; me: Me; open: (id: string) => void }) {
  const [problem, setProblem] = useState('')
  return (
    <>
      {problem && <Blocked>{problem}</Blocked>}
      <table>
        <thead>
          <tr>
            <th>When</th>
            <th>Student</th>
            <th>What</th>
            {me.role !== 'counsellor' && <th>Counsellor</th>}
            <th>
              <span className="sr-only">Change</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {tasks.map((t) => (
            <tr key={t.id} className={cn(t.overdue && 'shadow-[inset_4px_0_0_var(--amber)]')}>
              <td className="whitespace-nowrap">
                {day(t.due_at)}, {time(t.due_at)} {t.overdue && <Badge variant="risk">Overdue</Badge>}
              </td>
              <td>
                <button className="cursor-pointer font-semibold text-primary underline underline-offset-3" onClick={() => open(t.student)}>
                  {t.name}
                </button>
              </td>
              <td>
                {t.what} {t.promised && <span className="text-muted-foreground">(promised)</span>}
              </td>
              {me.role !== 'counsellor' && <td>{t.staff}</td>}
              <td>
                <TaskActions student={t.student} task={t} onProblem={setProblem} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

export function FollowUps({ me, open }: { me: Me; open: (id: string) => void }) {
  const [page, setPage] = useState(1)
  const { data, error } = useTasks(page)
  return (
    <section className="grid content-start gap-3 overflow-y-auto p-5">
      <div className="flex items-baseline gap-4">
        <h1>Follow-ups</h1>
        {data && (
          <p className="text-muted-foreground">
            {data.total} open, {data.overdue} overdue
          </p>
        )}
      </div>
      <Problem error={error} />
      {!data && !error && <p>Loading follow-ups…</p>}
      {data?.total === 0 && <p>No open follow-ups. Make one from a promise in a student's brief.</p>}
      {data && data.total > 0 && <TaskTable tasks={data.items} me={me} open={open} />}
      {data && data.pages > 1 && (
        <div className="flex items-center gap-3">
          <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
            Previous
          </Button>
          Page {data.page} of {data.pages}
          <Button variant="outline" size="sm" disabled={page >= data.pages} onClick={() => setPage(page + 1)}>
            Next
          </Button>
        </div>
      )}
    </section>
  )
}
