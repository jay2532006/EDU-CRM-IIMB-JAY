import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Check } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { call, day, message, time, type Brief as Data } from './api'
import { Blocked, Problem } from './parts'
import { TaskForm } from './Tasks'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

/** What the student wants, worries about and was promised. Every line opens the message it came from. */
export function Brief({ student, onSource }: { student: string; onSource: (event: string) => void }) {
  const client = useQueryClient()
  const { data, error } = useQuery({ queryKey: ['leads', 'brief', student], queryFn: () => call<Data>(`/api/students/${student}/brief`) })
  const [making, setMaking] = useState<string | null>(null)
  const [problem, setProblem] = useState('')

  if (error) return <Problem error={error} />
  if (!data) return <p className="text-muted-foreground">Reading the conversation…</p>
  const parts = [
    ['Worried about', data.concerns],
    ['Interested in', data.interests],
    ['Waiting for an answer', data.questions],
  ] as const
  const empty = !data.promises.length && parts.every(([, points]) => !points.length)

  const save = (event: string) => async (e: FormEvent<HTMLFormElement>, body: { what: string; due_at: string }) => {
    e.preventDefault()
    try {
      await call(`/api/students/${student}/followups`, { ...body, source: event })
      setMaking(null)
      setProblem('')
    } catch (error) {
      setProblem(message(error))
    }
    await client.invalidateQueries({ queryKey: ['leads'] })
  }

  return (
    <section aria-label="Brief">
      <div className="mb-1 flex items-center justify-between gap-2">
        <h3>Brief</h3>
        <Badge variant="outline">{data.source === 'gemini' ? 'AI brief by Gemini' : 'Basic summary'}</Badge>
      </div>
      {data.coming && (
        <p role="status" className="text-sm text-muted-foreground">
          Gemini is preparing a fuller brief.
        </p>
      )}
      {empty && <p className="text-muted-foreground">Nothing to sum up yet.</p>}
      {parts.map(
        ([title, points]) =>
          points.length > 0 && (
            <div key={title} className="mt-2">
              <h4 className="text-sm text-muted-foreground">{title}</h4>
              <ul>
                {points.map((p, i) => (
                  <li key={i}>
                    <Source text={p.text} open={() => onSource(p.event)} />
                  </li>
                ))}
              </ul>
            </div>
          ),
      )}
      {data.promises.length > 0 && (
        <div className="mt-2">
          <h4 className="text-sm text-muted-foreground">Promised</h4>
          <ul className="grid gap-1.5">
            {data.promises.map((p, i) => (
              <li key={i}>
                <Source text={p.text} open={() => onSource(p.event)} />
                {p.task ? (
                  <span className="flex items-center gap-1 text-sm text-primary">
                    <Check aria-hidden className="size-4" /> {p.task.done ? 'Done' : `Task: ${day(p.task.due_at)}, ${time(p.task.due_at)}`}
                  </span>
                ) : making === p.event + i ? (
                  <TaskForm what={p.what} due={p.due_at} onSubmit={save(p.event)} onCancel={() => setMaking(null)} />
                ) : (
                  <Button variant="outline" size="xs" onClick={() => setMaking(p.event + i)}>
                    Make a task{p.due_at && new Date(p.due_at) > new Date() ? ` for ${day(p.due_at)}, ${time(p.due_at)}` : ''}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
      {problem && <Blocked>{problem}</Blocked>}
    </section>
  )
}

const Source = ({ text, open }: { text: string; open: () => void }) => (
  <button title="Show the message" onClick={open} className="cursor-pointer text-left leading-snug decoration-1 underline-offset-3 hover:underline">
    {text}
  </button>
)
