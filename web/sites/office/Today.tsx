import { useQuery } from '@tanstack/react-query'
import { TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { call, type CallStart, type Me, type Queue } from './api'
import { cn } from './lib/utils'
import { Problem, Tags } from './parts'
import { Record } from './Record'
import { TaskTable, useTasks } from './Tasks'
import { Button } from './ui/button'

export const useQueue = () => useQuery({ queryKey: ['leads', 'recovery'], queryFn: () => call<Queue>('/api/recovery') })

type Props = { me: Me; open: string | null; setOpen: (id: string) => void; arrived: string[]; onCall: (c: CallStart) => void; inCall: boolean }

/** The counsellor's day: who is about to be lost, why, and one click to do something about it. */
export function Today({ me, open, setOpen, arrived, onCall, inCall }: Props) {
  const { data, error } = useQueue()
  const [recover, setRecover] = useState({ id: '', n: 0 })
  const { data: tasks } = useTasks(1)
  const first = data?.items.find((i) => i.at_risk)
  const newest = data?.items.find((i) => i.id === arrived[0])

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className={cn('flex items-center gap-4 border-b px-4 py-2', first && 'border-l-4 border-l-risk')}>
        {data && (
          <>
            <h1 className={cn('flex items-center gap-2', first && 'text-risk')}>
              {first && <TriangleAlert aria-hidden className="size-5" />}
              {data.at_risk === 0 ? 'No admission is about to be lost' : `${data.at_risk} admission${data.at_risk > 1 ? 's' : ''} about to be lost`}
            </h1>
            {first && (
              <Button
                onClick={() => {
                  setOpen(first.id)
                  setRecover((r) => ({ id: first.id, n: r.n + 1 }))
                }}
              >
                Recover now
              </Button>
            )}
            <p role="status" className="ml-auto">
              Recovered today: <strong>{data.recovered_today}</strong>
            </p>
          </>
        )}
        <Problem error={error} />
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-[18rem_minmax(0,1fr)] 2xl:grid-cols-[22rem_minmax(0,1fr)]">
        <section aria-label="Priority" className="min-h-0 overflow-y-auto border-r bg-card">
          <p role="status" className="sr-only">
            {newest && `New enquiry: ${newest.name}`}
          </p>
          {!data && !error && <p className="p-3 text-muted-foreground">Working out who needs you first…</p>}
          {data?.total === 0 && <p className="p-3">Nobody is waiting for you. New enquiries appear here by themselves.</p>}
          <ul>
            {data?.items.map((i) => (
              <li key={i.id} className={cn('relative border-b px-3 py-2 hover:bg-accent', i.id === open && 'bg-accent shadow-[inset_3px_0_0_var(--green)]', arrived.includes(i.id) && 'animate-arrive')}>
                <div className="flex items-baseline justify-between gap-2">
                  <button className="cursor-pointer truncate text-left font-semibold after:absolute after:inset-0" aria-current={i.id === open || undefined} onClick={() => setOpen(i.id)}>
                    {i.name}
                  </button>
                  <span className={cn('shrink-0 rounded-sm border px-1.5 font-semibold', i.at_risk ? 'border-risk text-risk' : 'text-muted-foreground')}>
                    {i.points}
                    <span className="sr-only"> points{i.at_risk && ', about to be lost'}</span>
                  </span>
                </div>
                {arrived.includes(i.id) && i.assigned_why && <p className="text-sm leading-snug font-medium text-primary">New. {i.assigned_why}</p>}
                <ul className="text-sm leading-snug text-muted-foreground">
                  {i.reasons.map((r) => (
                    <li key={r.text}>{r.text}</li>
                  ))}
                </ul>
                <div className="flex flex-wrap gap-1.5 text-sm text-muted-foreground empty:hidden">
                  <Tags student={i} />
                  {me.role !== 'counsellor' && (i.counsellor ?? 'Nobody assigned')}
                </div>
              </li>
            ))}
          </ul>
          {data && data.total > data.items.length && <p className="p-3 text-sm text-muted-foreground">Showing the first {data.items.length} of {data.total}.</p>}
        </section>
        {open ? (
          <Record key={open} id={open} me={me} onCall={onCall} inCall={inCall} recover={recover.id === open ? recover.n : 0} />
        ) : (
          <div className="grid content-start gap-3 overflow-y-auto p-6">
            <p className="text-muted-foreground">{first ? 'Choose a student, or press Recover now to start with the most urgent one.' : 'Choose a student to see their timeline.'}</p>
            {!!tasks?.items.length && (
              <section aria-label="Next follow-ups" className="max-w-5xl">
                <h2 className="mb-2">Next follow-ups</h2>
                <TaskTable tasks={tasks.items.slice(0, 8)} me={me} open={setOpen} />
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
