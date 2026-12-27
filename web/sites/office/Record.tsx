import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, UserRound } from 'lucide-react'
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { call, day, message, time, type CallStart, type Draft, type Me, type StudentRecord, type TimelineItem, type Way } from './api'
import { Brief } from './Brief'
import { CallButtons, Composer } from './Composer'
import { Blocked, CHANNEL, Problem, Tags } from './parts'
import { StageSelect, useMove } from './Stage'
import { TaskActions } from './Tasks'
import { useQueue } from './Today'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

type Props = { id: string; me: Me; onCall: (c: CallStart) => void; inCall: boolean; recover?: number }

/** `recover` goes up each time somebody presses Recover now for this student. */
export function Record({ id, me, onCall, inCall, recover = 0 }: Props) {
  const [problem, setProblem] = useState('')
  const { move, dialog, busy } = useMove(setProblem)
  const { data: student, error } = useQuery({ queryKey: ['leads', 'record', id], queryFn: () => call<StudentRecord>(`/api/students/${id}`) })
  const { data: queue } = useQueue()
  const [draft, setDraft] = useState<Draft | null>(null)
  const [source, setSource] = useState<{ event: string } | null>(null)
  const risk = queue?.items.find((i) => i.id === id && i.at_risk)
  const write = () => call<Draft>(`/api/students/${id}/draft`).then(setDraft, (e) => setProblem(message(e)))
  useEffect(() => {
    if (recover) void write()
  }, [recover])

  if (error)
    return (
      <div className="p-6">
        <Problem error={error} />
        <p className="text-muted-foreground">The attempt is in the security log.</p>
      </div>
    )
  if (!student) return <p className="p-6 text-muted-foreground">Opening the record…</p>
  return (
    <article className="grid min-h-0 grid-cols-[minmax(0,1fr)_19rem] 2xl:grid-cols-[minmax(0,1fr)_25rem]" aria-label={student.name}>
      <div className="flex min-h-0 flex-col">
        <header className="grid gap-1 border-b px-5 py-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h2 className="text-2xl">{student.name}</h2>
            <Tags student={student} />
            {student.is_synthetic && <Badge variant="outline">Sample record</Badge>}
            <span className="ml-auto flex items-center gap-2">
              Stage <StageSelect student={student} move={move} disabled={busy} className="w-36" />
            </span>
          </div>
          <div className="flex items-center gap-2">
            <p className="flex-1 text-muted-foreground">
              {student.course}, came from {student.source}
              {student.phone && <span className="ml-3">{student.phone}</span>}
            </p>
            <CallButtons student={student} onStart={onCall} busy={inCall} />
          </div>
          {problem && <Blocked>{problem}</Blocked>}
          {risk && (
            <div className="mt-1 flex items-center gap-3 border-l-4 border-risk bg-card px-3 py-1.5">
              <p className="flex-1">
                <strong className="text-risk">About to be lost, {risk.points} points.</strong> {risk.reasons.map((r) => r.text).join('. ')}.
              </p>
              {!draft && (
                <Button size="sm" variant="outline" onClick={write}>
                  Write a draft
                </Button>
              )}
            </div>
          )}
        </header>
        <Timeline student={student} draft={draft} source={source} />
      </div>
      <aside className="grid content-start gap-5 overflow-y-auto border-l px-4 py-4" aria-label="Details">
        <Brief student={id} onSource={(event) => setSource({ event })} />
        <Facts student={student} me={me} />
      </aside>
      {dialog}
    </article>
  )
}

// ---------- timeline ----------

type Page = { items: TimelineItem[]; page: number; more: boolean }

function Timeline({ student, draft, source }: { student: StudentRecord; draft: Draft | null; source: { event: string } | null }) {
  const id = student.id
  const { data, error, hasNextPage, fetchNextPage, isFetchingNextPage } = useInfiniteQuery({
    queryKey: ['leads', 'timeline', id],
    queryFn: ({ pageParam }) => call<Page>(`/api/students/${id}/timeline?page=${pageParam}`),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.more ? last.page + 1 : undefined),
  })
  const items = data?.pages.flatMap((p) => p.items) ?? []
  // Shows the message behind a line of the brief, reading older pages until it is there.
  const loaded = !!source && items.some((i) => i.id === source.event)
  useEffect(() => {
    if (!source) return
    if (!loaded) return void (hasNextPage && !isFetchingNextPage && fetchNextPage())
    const item = document.getElementById(source.event)
    item?.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
    item?.focus({ preventScroll: true })
  }, [source, loaded, items.length])
  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
      {data && <Composer student={student} draft={draft} lastInbound={items.flatMap((i) => (i.kind === 'message' && i.direction === 'inbound' ? [i.channel] : []))[0]} />}
      <Problem error={error} />
      {!data && !error && <p className="text-muted-foreground">Loading the timeline…</p>}
      <ol aria-label="Timeline" className="mt-4 max-w-4xl">
        {items.map((item, i) => (
          <li key={item.id} id={item.id} tabIndex={-1} className="focus:bg-accent focus:outline-2 focus:outline-offset-4 focus:outline-primary">
            {(i === 0 || day(items[i - 1].at) !== day(item.at)) && <h3 className="pt-3 pb-1 text-sm text-muted-foreground">{day(item.at)}</h3>}
            <Item item={item} />
          </li>
        ))}
      </ol>
      {hasNextPage && (
        <Button variant="outline" className="mt-3" disabled={isFetchingNextPage} onClick={() => fetchNextPage()}>
          Show older
        </Button>
      )}
    </div>
  )
}

const STATUS: Partial<Record<string, string>> = {
  blocked: 'Blocked: not a test recipient',
  failed: 'Not delivered',
  sending: 'Sending',
  delivered: 'Delivered',
  invited: 'Waiting for the student',
  joined: 'In the call',
  missed: 'Not joined',
}

function Item({ item }: { item: TimelineItem }) {
  if (item.kind !== 'message')
    return (
      <Line icon={item.kind === 'stage' ? <ArrowRight /> : <UserRound />} at={item.at}>
        <p className="text-muted-foreground">
          {item.kind === 'assigned' ? `Assigned to ${item.to}` : item.from ? `Moved from ${item.from} to ${item.to}` : 'New lead'}
          {item.staff && ` by ${item.staff}`}
          {item.text && `. ${item.text}`}
        </p>
      </Line>
    )
  const { label, icon: Icon } = CHANNEL[item.channel]
  const who = item.direction === 'inbound' ? 'Student' : (item.staff ?? 'Office')
  return (
    <Line icon={<Icon />} at={item.at} strong>
      <p className="flex flex-wrap items-center gap-x-2 text-sm">
        <strong>{who}</strong>
        <span className="text-muted-foreground">{label}</span>
        {item.is_simulated && <Badge variant="outline">Simulated</Badge>}
        {item.provider === 'mailpit' && <Badge variant="outline">Local test mailbox</Badge>}
        {STATUS[item.status] && <Badge variant={item.status === 'blocked' ? 'blocked' : item.status === 'failed' || item.status === 'missed' ? 'risk' : 'secondary'}>{STATUS[item.status]}</Badge>}
      </p>
      <p className={item.direction === 'inbound' ? 'max-w-[62ch] whitespace-pre-wrap font-medium' : 'max-w-[62ch] whitespace-pre-wrap'}>{item.text}</p>
    </Line>
  )
}

const Line = ({ icon, at, strong, children }: { icon: ReactNode; at: string; strong?: boolean; children: ReactNode }) => (
  <div className="relative grid grid-cols-[1.75rem_minmax(0,1fr)_4.5rem] gap-x-3 pb-3 before:absolute before:top-7 before:bottom-0 before:left-[0.85rem] before:w-px before:bg-border">
    <span aria-hidden className={`grid size-7 place-items-center rounded-full border bg-card [&>svg]:size-3.5 ${strong ? 'border-primary text-primary' : 'text-muted-foreground'}`}>
      {icon}
    </span>
    <div className="pt-0.5">{children}</div>
    <time dateTime={at} className="pt-1 text-right text-sm text-muted-foreground">
      {time(at)}
    </time>
  </div>
)

// ---------- facts ----------

const APPLICATION = { not_started: 'Not started', incomplete: 'Incomplete', complete: 'Complete' }

function Facts({ student, me }: { student: StudentRecord; me: Me }) {
  const client = useQueryClient()
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null)
  const canAssign = me.role !== 'counsellor'
  const { data: people = [] } = useQuery({ queryKey: ['counsellors'], queryFn: () => call<{ id: string; name: string }[]>('/api/counsellors'), enabled: canAssign })

  const post = async (path: string, body: unknown, done: string) => {
    try {
      await call(`/api/students/${student.id}/${path}`, body)
      setSaid({ ok: true, text: done })
      await client.invalidateQueries({ queryKey: ['leads'] })
      return true
    } catch (e) {
      setSaid({ ok: false, text: message(e) })
      return false
    }
  }
  const submit = (path: string, done: string) => async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const form = e.currentTarget
    if (await post(path, Object.fromEntries(new FormData(form)), done)) form.reset()
  }

  return (
    <>
      {student.followups.length > 0 && (
        <section>
          <h3>Next</h3>
          {student.followups.map((f) => (
            <div key={f.id} className={f.overdue ? 'mt-1 border-l-4 border-risk pl-2' : 'mt-1 border-l-4 pl-2'}>
              <span className="font-semibold">{f.what}</span>
              <br />
              {day(f.due_at)}, {time(f.due_at)} {f.promised && 'as promised'} {f.overdue && <Badge variant="risk">Overdue</Badge>}
              <TaskActions student={student.id} task={f} onProblem={(text) => setSaid(text ? { ok: false, text } : null)} />
            </div>
          ))}
        </section>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 [&>dt]:text-muted-foreground">
        <dt>Phone</dt>
        <dd>{student.phone ?? 'None'}</dd>
        <dt>Email</dt>
        <dd>{student.email ?? 'None'}</dd>
        <dt>Language</dt>
        <dd>{student.language}</dd>
        <dt>Deadline</dt>
        <dd>{student.deadline ? day(student.deadline) : 'Not set'}</dd>
        <dt>Application</dt>
        <dd>{APPLICATION[student.application]}</dd>
        <dt>Counsellor</dt>
        <dd>
          {student.counsellor ?? 'Nobody yet'}
          {student.assigned_why && <span className="block text-sm text-muted-foreground">{student.assigned_why}</span>}
        </dd>
      </dl>
      {canAssign && !student.counsellor && <Button onClick={() => post('allocate', {}, 'Given to the best match on shift.')}>Choose a counsellor for me</Button>}
      {said && (
        <p className={said.ok ? 'done' : 'blocked'} role={said.ok ? 'status' : 'alert'}>
          {said.text}
        </p>
      )}
      <section>
        <h3>May be contacted by</h3>
        <p className="text-sm text-muted-foreground">Change this when the student tells you. It is logged.</p>
        <ul className="mt-1 grid grid-cols-2 gap-x-3">
          {(Object.entries(student.consent) as [Way, boolean][]).map(([channel, yes]) => (
            <li key={channel}>
              <label className="flex items-center gap-1.5 font-normal">
                <input
                  type="checkbox"
                  className="m-0 inline w-auto"
                  checked={yes}
                  onChange={() => post('consent', { channel, granted: !yes }, `${CHANNEL[channel].label}: ${yes ? 'consent withdrawn. EduCRM blocks it from now on.' : 'the student agrees.'}`)}
                />
                {CHANNEL[channel].label}
              </label>
            </li>
          ))}
        </ul>
        {student.is_minor && <p className="mt-1 text-sm text-muted-foreground">Under 18. {student.guardian_consent ? 'A guardian agreed on the form.' : 'No guardian has agreed.'}</p>}
      </section>
      <details>
        <summary className="cursor-pointer font-semibold">Add a contact</summary>
        <form className="mt-2 grid gap-2" onSubmit={submit('contacts', 'Saved in the vault. Only the masked form is shown.')}>
          <label>
            Type
            <select name="kind">
              <option value="phone">Phone</option>
              <option value="email">Email</option>
            </select>
          </label>
          <label>
            Number or address
            <input name="value" autoComplete="off" required maxLength={200} />
          </label>
          <Button variant="outline">Save to vault</Button>
        </form>
      </details>
      {canAssign && (
        <details>
          <summary className="cursor-pointer font-semibold">{student.counsellor ? 'Reassign' : 'Assign by name'}</summary>
          <form className="mt-2 grid gap-2" onSubmit={submit('reassign', 'Assigned.')}>
            <label>
              New counsellor
              <select name="user_id" required defaultValue="">
                <option value="" disabled>
                  Choose a person
                </option>
                {people.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Reason
              <input name="reason" required minLength={5} maxLength={200} autoComplete="off" />
            </label>
            <Button variant="outline">Assign</Button>
          </form>
        </details>
      )}
    </>
  )
}
