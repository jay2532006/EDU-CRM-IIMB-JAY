export type Me = { name: string; role: 'counsellor' | 'team_lead' | 'manager'; device: string }
export type AuditRow = { id: number; at: string; staff: string | null; device: string | null; student: string | null; action: string; decision: 'allowed' | 'refused'; reason: string; ip: string }

export const STAGES = ['New', 'Contacted', 'Qualified', 'Counselling', 'Applied', 'Confirmed', 'Lost'] as const
export type Stage = (typeof STAGES)[number]
export type Channel = 'call' | 'whatsapp' | 'sms' | 'email' | 'webchat' | 'video' | 'walkin' | 'note'

/** The channels a student can agree to. */
export type Way = Exclude<Channel, 'walkin' | 'note'>
export type Adapter = { adapter: string; channels: Channel[]; simulated: boolean; ok: boolean; note: string }
export type CallStart = { id: string; kind: 'call' | 'video'; student: string; url: string; token: string; via: 'webchat' | 'email'; name: string }

export type Student = {
  id: string
  name: string
  course: string
  language: string
  phone: string | null
  email: string | null
  is_minor: boolean
  is_synthetic: boolean
  is_provisional: boolean
  counsellor: string | null
  stage: Stage
  source: string
}
export type StudentRecord = Student & {
  deadline: string | null
  application: 'not_started' | 'incomplete' | 'complete'
  assigned_why: string | null
  guardian_consent: boolean
  consent: Record<Way, boolean>
  blocked: Record<Way, string | null> // Why this channel cannot be used right now.
  followups: { id: string; what: string; due_at: string; promised: boolean; overdue: boolean }[]
}
export type TimelineItem = { id: string; at: string; staff: string | null; text: string | null } & (
  | { kind: 'message'; channel: Channel; direction: 'inbound' | 'outbound' | 'internal'; type: string; status: string; provider: string; is_simulated: boolean }
  | { kind: 'stage'; from: Stage | null; to: Stage }
  | { kind: 'assigned'; to: string }
)
type Point = { text: string; event: string }
export type Brief = {
  source: 'gemini' | 'rules'
  coming: boolean
  interests: Point[]
  concerns: Point[]
  questions: Point[]
  promises: (Point & { due_at: string | null; what: string; task: { due_at: string; done: boolean } | null })[]
}
export type QueueItem = Student & { points: number; at_risk: boolean; reasons: { points: number; text: string }[]; assigned_why: string | null }
export type Queue = { items: QueueItem[]; total: number; at_risk: number; recovered_today: number }
export type Draft = { channel: Exclude<Way, 'call' | 'video'> | null; text: string }
export type Task = { id: string; student: string; name: string; staff: string; what: string; due_at: string; promised: boolean; overdue: boolean }

export type Review = { id: string; at: string; student: Student; matches: Student[]; hidden: number; suggested: string | null }

/** What the server pushes. "leads": read student data again. "changed": read devices and sessions again. */
export type LiveMessage = { type: 'leads'; student?: string; new?: boolean; wrote?: string } | { type: 'changed' } | { type: 'refused'; event: AuditRow }

export class Refusal extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message)
  }
}

export async function call<T>(path: string, body?: unknown, method = body === undefined ? 'GET' : 'POST'): Promise<T> {
  const reply = await fetch(path, {
    method,
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  }).catch(() => {
    throw new Refusal(0, 'The office server did not answer. Try again.')
  })
  // Nginx answers with a page, not JSON, when this device is no longer allowed. Reload to show it.
  if (reply.status === 403 && reply.headers.get('content-type')?.includes('html')) location.reload()
  const data = await reply.json().catch(() => null)
  if (!reply.ok) {
    if (reply.status === 401 || reply.status === 423) window.dispatchEvent(new CustomEvent('signed-out', { detail: data?.detail }))
    throw new Refusal(reply.status, data?.detail ?? 'Something went wrong. Try again.')
  }
  return data
}

export const message = (e: unknown) => (e instanceof Error ? e.message : 'Something went wrong. Try again.')

const show = (options: Intl.DateTimeFormatOptions) => (iso: string) => new Date(iso).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', ...options })
export const clock = show({ day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', second: '2-digit' })
export const day = show({ weekday: 'short', day: 'numeric', month: 'short' })
/** For a date and time field. Always office time, whatever this computer is set to. */
export const toField = (iso: string) => new Date(iso).toLocaleString('sv-SE', { timeZone: 'Asia/Kolkata' }).slice(0, 16).replace(' ', 'T')
export const fromField = (value: FormDataEntryValue | null) => `${value}:00+05:30`
export const time = show({ hour: 'numeric', minute: '2-digit' })
