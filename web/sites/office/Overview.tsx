import { useQuery } from '@tanstack/react-query'
import { Check, CircleAlert, CircleSlash } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { AuditTable } from './Activity'
import { call, clock, message, time, type Adapter, type AuditRow, type LiveMessage, type Stage } from './api'
import type { AiStatus } from './Architecture'
import { Bar } from './parts'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

type Device = { id: string; name: string; status: 'pending' | 'approved' | 'revoked'; fingerprint: string; this_device: boolean }
type Session = { id: string; staff: string; role: string; device: string; since: string; locked: string | null; this_session: boolean }
type Alert = { id: string; staff: string; score: number; signals: string[]; locked: boolean; at: string; closed_at: string | null; closed_by: string | null; closed_reason: string | null }
type Verified = { ok: boolean; broken_row: number | null; why: string; checked: number }

const FEED = 8

/** The manager's one live screen. Nothing here needs a reload. */
export function Overview() {
  const [feed, setFeed] = useState<AuditRow[]>([])
  const [devices, setDevices] = useState<Device[]>([])
  const [sessions, setSessions] = useState<Session[]>([])
  const [alerts, setAlerts] = useState<Alert[]>([])
  const [closing, setClosing] = useState<string | null>(null)
  const [verified, setVerified] = useState<Verified | null>(null)
  const [asking, setAsking] = useState<Session | null>(null)
  const [problem, setProblem] = useState('')

  const load = useCallback(async () => {
    try {
      const [d, s, a, r] = await Promise.all([call<Device[]>('/api/devices'), call<Session[]>('/api/sessions'), call<AuditRow[]>('/api/audit'), call<Alert[]>('/api/alerts')])
      setAlerts(r)
      setDevices(d)
      setSessions(s)
      setFeed(a.filter((r) => r.decision === 'refused').slice(0, FEED))
    } catch (e) {
      setProblem(message(e))
    }
  }, [])

  useEffect(() => {
    void load()
    const live = (e: Event) => {
      const news = (e as CustomEvent<LiveMessage>).detail
      if (news.type === 'leads') return
      if (news.type === 'changed') return void load()
      const { event } = news
      setFeed((old) => [event, ...old.filter((r) => r.id !== event.id)].slice(0, FEED))
      // A refused new certificate appears in the device list, so read it again.
      if (event.action === 'gate') call<Device[]>('/api/devices').then(setDevices, () => {})
    }
    window.addEventListener('live', live)
    return () => window.removeEventListener('live', live)
  }, [load])

  const run = (path: string, body: unknown = {}) =>
    call(path, body).then(
      () => {
        setProblem('')
        setAsking(null)
        setClosing(null)
        return load()
      },
      (e) => setProblem(message(e)),
    )
  const verify = () => call<Verified>('/api/audit/verify', {}).then(setVerified, (e) => setProblem(message(e)))

  return (
    <div className="grid content-start items-start gap-x-8 gap-y-6 overflow-y-auto p-5 lg:grid-cols-[minmax(0,1fr)_24rem] 2xl:grid-cols-[minmax(0,1fr)_32rem]">
      {problem && (
        <p className="blocked col-span-full" role="alert">
          {problem}
        </p>
      )}
      <section aria-label="Incidents" className="col-span-full">
        <div className="mb-2 flex items-baseline gap-4">
          <h1>Incidents</h1>
          {!alerts.some((a) => !a.closed_at) && <p className="text-muted-foreground">Nothing needs your review.</p>}
        </div>
        {alerts.length > 0 && (
          <ul className="grid gap-2">
            {alerts.map((a) => (
              <li key={a.id} className={a.closed_at ? 'border bg-card px-4 py-2 text-muted-foreground' : 'border border-l-4 border-l-destructive bg-card px-4 py-3'}>
                <div className="flex flex-wrap items-center gap-3">
                  <strong className={a.closed_at ? undefined : 'text-lg'}>{a.staff}</strong>
                  {a.closed_at ? 'Reviewed' : <Badge variant="blocked">{a.locked ? 'Session locked, needs review' : 'Needs review'}</Badge>}
                  <span className="flex-1">
                    {a.score} points: {a.signals.join(', ')}. {clock(a.at)}
                    {a.closed_at && `. ${a.closed_by}: ${a.closed_reason}`}
                  </span>
                  {!a.closed_at && closing !== a.id && <Button onClick={() => setClosing(a.id)}>{a.locked ? 'Review and unlock' : 'Mark as reviewed'}</Button>}
                </div>
                {closing === a.id && (
                  <form
                    className="mt-2 flex items-end gap-2"
                    onSubmit={(e) => {
                      e.preventDefault()
                      void run(`/api/alerts/${a.id}/close`, { reason: new FormData(e.currentTarget).get('reason') })
                    }}
                  >
                    <label className="flex-1">
                      What did you find?
                      <input name="reason" required minLength={5} maxLength={200} autoComplete="off" autoFocus />
                    </label>
                    <Button>{a.locked ? 'Unlock' : 'Save'}</Button>
                    <Button type="button" variant="outline" onClick={() => setClosing(null)}>
                      Cancel
                    </Button>
                  </form>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
      <div className="grid gap-6">
        <section aria-label="Refused attempts">
          <div className="mb-2 flex items-center gap-4">
            <h1>Refused attempts</h1>
            <span className="note flex-1">Updates live</span>
            <Button onClick={verify}>Verify log</Button>
          </div>
          {verified && (
            <p className={verified.ok ? 'done mb-2' : 'blocked mb-2'} role="status">
              {verified.ok
                ? `The log is intact. ${verified.checked} rows checked against the copy kept outside the database.`
                : `Row ${verified.broken_row} is broken. ${verified.why}`}
            </p>
          )}
          {feed.length ? <AuditTable rows={feed} refusals /> : <p>No refused attempts yet. A blocked device, an export or a look at someone else's student appears here at once.</p>}
        </section>
        <div className="grid grid-cols-2 items-start gap-8">
          <section>
            <h2 className="mb-2">Devices</h2>
            <table>
              <tbody>
                {devices.map((d) => (
                  <tr key={d.id}>
                    <td>
                      {d.name} <span className="note block font-mono text-xs">{d.fingerprint}</span>
                    </td>
                    <td>{d.status === 'revoked' ? <Badge variant="blocked">Revoked</Badge> : d.status === 'pending' ? 'Waiting for approval' : 'Approved'}</td>
                    <td>
                      {d.this_device ? (
                        <span className="note">This device</span>
                      ) : d.status === 'approved' ? (
                        <Button variant="outline" size="sm" onClick={() => run(`/api/devices/${d.id}/revoke`)}>Revoke</Button>
                      ) : (
                        <Button variant="outline" size="sm" onClick={() => run(`/api/devices/${d.id}/approve`)}>Approve</Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
          <section>
            <h2 className="mb-2">Signed-in staff</h2>
            <table>
              <tbody>
                {sessions.map((s) => (
                  <tr key={s.id}>
                    <td>
                      {s.staff} <span className="note">on {s.device}</span>
                      {s.locked ? (
                        <span className="block">
                          <Badge variant="blocked">Locked</Badge> {s.locked}
                        </span>
                      ) : (
                        <span className="note block">Since {time(s.since)}</span>
                      )}
                    </td>
                    <td className="w-px whitespace-nowrap">{s.this_session ? <span className="note">You</span> : <Button variant="outline" size="sm" onClick={() => setAsking(s)}>{s.locked ? 'Unlock' : 'Lock'}</Button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {asking && (
              <form
                className="mt-4 grid gap-3"
                onSubmit={(e) => {
                  e.preventDefault()
                  void run(`/api/sessions/${asking.id}/${asking.locked ? 'unlock' : 'lock'}`, { reason: new FormData(e.currentTarget).get('reason') })
                }}
              >
                <label>
                  Reason to {asking.locked ? 'unlock' : 'lock'} {asking.staff}
                  <input name="reason" required minLength={5} maxLength={200} autoComplete="off" autoFocus />
                </label>
                <div className="mb-3 flex items-center gap-4">
                  <Button>{asking.locked ? 'Unlock' : 'Lock'}</Button>
                  <Button variant="outline" type="button" onClick={() => setAsking(null)}>
                    Cancel
                  </Button>
                </div>
              </form>
            )}
          </section>
        </div>
      </div>
      <div className="grid gap-6">
        <Funnel />
        <Health />
      </div>
    </div>
  )
}

function Funnel() {
  const { data } = useQuery({ queryKey: ['leads', 'funnel'], queryFn: () => call<{ stages: { stage: Stage; reached: number; now: number }[] }>('/api/funnel') })
  const most = Math.max(1, ...(data?.stages.map((s) => s.reached) ?? []))
  return (
    <section aria-label="Funnel">
      <h2>Funnel</h2>
      <p className="note mb-1">Leads that ever reached each stage.</p>
      <table>
        <thead className="sr-only">
          <tr>
            <th>Stage</th>
            <th>Reached</th>
            <th>Now</th>
          </tr>
        </thead>
        <tbody>
          {data?.stages.map((s) => (
            <tr key={s.stage}>
              <td className="w-px py-1!">{s.stage}</td>
              <td className="py-1!">
                <Bar value={s.reached} of={most} label={String(s.reached)} />
              </td>
              <td className="w-px py-1! text-right whitespace-nowrap text-muted-foreground">{s.now} now</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

const SERVICE: Record<string, string> = { webchat: 'Web chat', livekit: 'Voice and video', walkin: 'Walk-in', email: 'Email', simulator: 'WhatsApp, SMS and phone', broker: 'Contact broker' }

function Health() {
  const { data: channels } = useQuery({ queryKey: ['channels'], queryFn: () => call<Adapter[]>('/api/channels'), refetchInterval: 30_000, staleTime: 0 })
  const { data: ai } = useQuery({ queryKey: ['ai'], queryFn: () => call<AiStatus>('/api/ai'), refetchInterval: 30_000, staleTime: 0 })
  const rows = [
    ...(channels ?? []).map((c) => ({ name: SERVICE[c.adapter] ?? c.adapter, ok: c.ok, off: false, simulated: c.simulated, says: c.adapter === 'livekit' || c.adapter === 'email', note: c.note })),
    ...(ai ? [{ name: 'Brief by Gemini', ok: ai.ok, off: ai.mode === 'rules', simulated: false, says: true, note: ai.note }] : []),
  ]
  return (
    <section aria-label="Channel health">
      <h2>Channels</h2>
      <p className="note mb-1">Checked every 30 seconds.</p>
      <ul className="border bg-card">
        {rows.map((r) => (
          <li key={r.name} className="flex items-start gap-2 border-b px-3 py-1.5 last:border-b-0">
            {r.off ? <CircleSlash aria-hidden className="mt-1 size-4" /> : r.ok ? <Check aria-hidden className="mt-1 size-4 text-primary" /> : <CircleAlert aria-hidden className="mt-1 size-4" />}
            <span className="flex-1">
              {r.name} {r.simulated && <Badge variant="outline">Simulated</Badge>}
              {(!r.ok || r.says) && <span className="note block text-sm">{r.note}</span>}
            </span>
            <span className={r.ok ? undefined : 'font-semibold'}>{r.off ? 'Off' : r.ok ? 'Working' : 'Not working'}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
