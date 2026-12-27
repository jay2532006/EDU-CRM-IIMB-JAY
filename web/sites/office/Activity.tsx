import { useEffect, useState } from 'react'
import { call, clock, message, type AuditRow, type Me } from './api'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

const TITLE = { counsellor: 'My activity', team_lead: 'Team activity', manager: 'All activity' }

const ACTION: Record<string, string> = {
  gate: 'Open EduCRM', login: 'Sign in', logout: 'Sign out', login_limit: 'Sign in too often', login_locked: 'Sign in while locked', session: 'Use a sign-in',
  role: "Open another role's page", risk: 'Risk rules', export: 'Export', simulator: 'Simulator', walkin: 'Add a walk-in', arrival: 'New enquiry', call: 'Call', 'call.join': 'Join a call',
  'cost.change': 'Change the cost page', 'audit.verify': 'Verify the log', 'alert.review': 'Review an incident', 'device.approve': 'Approve a device', 'device.revoke': 'Revoke a device',
  'session.lock': 'Lock a session', 'session.unlock': 'Unlock a session', 'student.allocate': 'Choose a counsellor', 'student.brief': 'Read a brief', 'student.call': 'Call a student',
  'student.consent': 'Change consent', 'student.contact': 'Add a contact', 'student.draft': 'Ask for a draft', 'student.followup': 'Change a follow-up', 'student.list': 'List students',
  'student.message': 'Send a message', 'student.note': 'Add a note', 'student.reassign': 'Reassign a student', 'student.review': 'Decide a match', 'student.search': 'Search',
  'student.stage': 'Move a lead', 'student.timeline': 'Read a timeline', 'student.view': 'Open a student',
}

/** `refusals`: a shorter table for the live feed. It shows only the newest refusals, so the result, the date and the record number are left out. Activity has them. */
export function AuditTable({ rows, refusals }: { rows: AuditRow[]; refusals?: boolean }) {
  return (
    <table>
      <thead>
        <tr>
          <th>Row</th>
          <th>Time</th>
          <th>Who</th>
          <th>Action</th>
          {!refusals && <th>Result</th>}
          <th>Reason</th>
          {!refusals && <th>Student</th>}
          <th>Device</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.id}>
            <td>{r.id}</td>
            <td className="whitespace-nowrap">{refusals ? clock(r.at).split(', ')[1] : clock(r.at)}</td>
            <td className="whitespace-nowrap">{r.staff ?? 'Not signed in'}</td>
            <td className="whitespace-nowrap">{ACTION[r.action] ?? r.action}</td>
            {!refusals && <td>{r.decision === 'refused' ? <Badge variant="blocked">Refused</Badge> : 'Allowed'}</td>}
            <td>{r.reason}</td>
            {!refusals && <td>{r.student ?? '–'}</td>}
            <td className="whitespace-nowrap">{r.device ?? r.ip}</td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

export function Activity({ me }: { me: Me }) {
  const [rows, setRows] = useState<AuditRow[] | null>(null)
  const [more, setMore] = useState(true)
  const [problem, setProblem] = useState('')

  const load = (before?: number) =>
    call<AuditRow[]>(`/api/audit${before ? `?before=${before}` : ''}`).then(
      (next) => {
        setRows((old) => (before ? [...(old ?? []), ...next] : next))
        setMore(next.length === 50)
      },
      (e) => setProblem(message(e)),
    )
  useEffect(() => void load(), [])

  return (
    <section className="grid content-start justify-items-start gap-3 overflow-y-auto p-5">
      <h1>{TITLE[me.role]}</h1>
      {problem && (
        <p className="blocked" role="alert">
          {problem}
        </p>
      )}
      {!rows && !problem && <p>Loading activity…</p>}
      {rows?.length === 0 && <p>Nothing has been logged yet.</p>}
      {rows && rows.length > 0 && <AuditTable rows={rows} />}
      {rows && rows.length > 0 && more && <Button variant="outline" onClick={() => load(rows[rows.length - 1].id)}>Show older rows</Button>}
    </section>
  )
}
