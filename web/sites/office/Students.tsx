import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { call, message, type CallStart, type Me, type Student } from './api'
import { cn } from './lib/utils'
import { Blocked, Problem, Tags } from './parts'
import { Record } from './Record'
import { Badge } from './ui/badge'
import { Button } from './ui/button'
import { WalkIn } from './WalkIn'

type Page = { students: Student[]; total: number; page: number; pages: number }

type Props = { me: Me; open: string | null; setOpen: (id: string) => void; arrived: string[]; onCall: (c: CallStart) => void; inCall: boolean }

export function Students({ me, open, setOpen, arrived, onCall, inCall }: Props) {
  const [typed, setTyped] = useState('')
  const [{ name, page }, setAsk] = useState({ name: '', page: 1 })
  const [refused, setRefused] = useState('')

  useEffect(() => {
    if (typed === name) return
    const wait = setTimeout(() => setAsk({ name: typed, page: 1 }), 250)
    return () => clearTimeout(wait)
  }, [typed, name])

  const { data, error } = useQuery({
    queryKey: ['leads', 'list', name, page],
    queryFn: () => call<Page>('/api/students/search', { name, page }),
    placeholderData: keepPreviousData,
  })
  const tryExport = () => call('/api/students/export', {}).catch((e) => setRefused(message(e)))
  const newest = data?.students.find((s) => s.id === arrived[0])

  return (
    <div className="grid min-h-0 flex-1 grid-cols-[20rem_minmax(0,1fr)] 2xl:grid-cols-[22rem_minmax(0,1fr)]">
      <section className="flex min-h-0 flex-col border-r bg-card">
        <div className="grid gap-2 border-b p-3">
          <div className="flex items-center justify-between">
            <h1>Students</h1>
            <span className="flex gap-1.5">
              <WalkIn />
              <Button variant="outline" size="sm" onClick={tryExport}>
                Export list
              </Button>
            </span>
          </div>
          <input type="search" aria-label="Search by name" placeholder="Search by name" value={typed} onChange={(e) => setTyped(e.target.value)} />
          {refused && <Blocked>{refused}</Blocked>}
          <Problem error={error} />
          <p role="status" className={cn('font-semibold text-primary', !newest && 'sr-only')}>
            {newest && `New enquiry: ${newest.name}`}
          </p>
        </div>
        <ul className="min-h-0 flex-1 overflow-y-auto">
          {!data && !error && <li className="p-3 text-muted-foreground">Loading students…</li>}
          {data?.total === 0 && <li className="p-3">{name ? 'No student of yours has that name.' : 'No students are assigned to you yet.'}</li>}
          {data?.students.map((s) => (
            <li key={s.id} className={cn('relative border-b px-3 py-2 hover:bg-accent', s.id === open && 'bg-accent shadow-[inset_3px_0_0_var(--green)]', arrived.includes(s.id) && 'animate-arrive')}>
              <div className="flex items-baseline justify-between gap-2">
                {/* The button covers the whole row, so the row is one big target with a short name. */}
                <button className="cursor-pointer truncate text-left font-semibold after:absolute after:inset-0" aria-current={s.id === open || undefined} onClick={() => setOpen(s.id)}>
                  {s.name}
                </button>
                <span className="shrink-0 text-sm text-muted-foreground">{s.stage}</span>
              </div>
              <div className="flex flex-wrap items-center gap-x-2 text-sm text-muted-foreground">
                {s.course}
                <Tags student={s} />
                {me.role !== 'counsellor' && (s.counsellor ? <span>{s.counsellor}</span> : <Badge variant="risk">Unassigned</Badge>)}
              </div>
            </li>
          ))}
        </ul>
        {data && data.total > 0 && (
          <div className="flex items-center justify-between border-t p-2 text-sm">
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setAsk({ name, page: page - 1 })}>
              Previous
            </Button>
            Page {data.page} of {data.pages}, {data.total} students
            <Button variant="outline" size="sm" disabled={page >= data.pages} onClick={() => setAsk({ name, page: page + 1 })}>
              Next
            </Button>
          </div>
        )}
      </section>
      {open ? <Record key={open} id={open} me={me} onCall={onCall} inCall={inCall} /> : <p className="p-6 text-muted-foreground">Choose a student to see their timeline. Every view is logged.</p>}
    </div>
  )
}
