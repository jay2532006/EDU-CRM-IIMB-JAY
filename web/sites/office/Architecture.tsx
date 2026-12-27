import { useQuery } from '@tanstack/react-query'
import { call, type Adapter } from './api'
import { Problem } from './parts'

export type AiStatus = { mode: 'gemini' | 'rules'; ok: boolean; note: string }
type Mark = 'Live' | 'Simulated' | 'Production path' | 'Refused' | 'Off' | 'Not answering'

const LINE: Record<Mark, { stroke: string; dash?: string }> = {
  Live: { stroke: 'var(--green)' },
  Simulated: { stroke: 'var(--ink)', dash: '7 4' },
  'Production path': { stroke: 'var(--quiet)', dash: '2 4' },
  Refused: { stroke: 'var(--red)' },
  Off: { stroke: 'var(--quiet)' },
  'Not answering': { stroke: 'var(--quiet)' },
}

function Part({ x, y, w = 210, title, lines, mark }: { x: number; y: number; w?: number; title: string; lines: string[]; mark: Mark }) {
  return (
    <g>
      <rect x={x} y={y} width={w} height={48 + lines.length * 17} rx={3} fill="var(--card)" strokeWidth={1.5} stroke={LINE[mark].stroke} strokeDasharray={LINE[mark].dash} />
      <text x={x + 12} y={y + 22} className="fill-foreground text-[15px] font-semibold">
        {title}
      </text>
      {lines.map((l, i) => (
        <text key={l} x={x + 12} y={y + 40 + i * 17} className="fill-muted-foreground text-[13px]">
          {l}
        </text>
      ))}
      <text x={x + 12} y={y + 40 + lines.length * 17} className="text-[13px] font-semibold" fill={LINE[mark].stroke}>
        {mark}
      </text>
    </g>
  )
}

const Path = ({ d, label, at, blocked, both }: { d: string; label?: string; at?: [number, number]; blocked?: boolean; both?: boolean }) => (
  <g>
    <path d={d} fill="none" stroke={blocked ? 'var(--red)' : 'var(--ink)'} strokeWidth={1.4} markerEnd={blocked ? 'url(#stop)' : 'url(#arrow)'} markerStart={both ? 'url(#arrow)' : undefined} />
    {label && at && (
      <text x={at[0]} y={at[1]} textAnchor="middle" className="fill-foreground stroke-background stroke-[5px] text-[13px] [paint-order:stroke]">
        {label}
      </text>
    )}
  </g>
)

/** What runs where, what is real, and what leaves the office. Marks follow the running system. */
export function Architecture() {
  const channels = useQuery({ queryKey: ['channels'], queryFn: () => call<Adapter[]>('/api/channels') })
  const { data: ai, error } = useQuery({ queryKey: ['ai'], queryFn: () => call<AiStatus>('/api/ai') })
  if (!channels.data || !ai) return <div className="p-5">{channels.error || error ? <Problem error={channels.error ?? error} /> : <p>Loading the diagram…</p>}</div>

  const adapter = (name: string) => channels.data.find((a) => a.adapter === name)
  const mark = (name: string): Mark => (adapter(name)?.ok ? 'Live' : 'Not answering')
  const local = adapter('email')?.note === 'Local test mailbox'
  const gemini: Mark = ai.mode === 'rules' ? 'Off' : ai.ok ? 'Live' : 'Not answering'
  return (
    <div className="grid content-start gap-6 overflow-y-auto p-5">
      <div>
        <h1>How EduCRM keeps contacts private</h1>
        <p className="max-w-[75ch] text-muted-foreground">
          Only the contact broker can read a phone number or an email address. The staff app asks it to send a message and never gets the contact back.
        </p>
      </div>
      <figure className="m-0 max-w-[1500px]">
        <svg viewBox="0 0 1200 632" role="img" aria-label="Diagram of the parts of EduCRM. The tables below say the same in words." className="w-full">
          <defs>
            <marker id="arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto-start-reverse">
              <path d="M0 0L8 4L0 8z" fill="var(--ink)" />
            </marker>
            <marker id="stop" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="13" markerHeight="13">
              <path d="M1 1L9 9M9 1L1 9" stroke="var(--red)" strokeWidth="1.8" />
            </marker>
          </defs>
          <rect x="272" y="44" width="634" height="460" rx="4" fill="#f1ece0" stroke="var(--line)" />
          <text x="288" y="68" className="fill-foreground font-display text-[16px] font-semibold">
            Office computer
          </text>

          <Path d="M105 60V20H1070V60" label="Encrypted call sound and picture" at={[590, 25]} both />
          <Path d="M105 125V196" />
          <Path d="M210 230H296" />
          <Path d="M210 344H284" blocked />
          <Path d="M403 422V396" />
          <Path d="M508 230H608" />
          <Path d="M508 353H560V258H608" />
          <Path d="M715 194V137" both />
          <Path d="M715 278V338" label="This computer only" at={[715, 311]} />
          <Path d="M715 405V428" />
          <Path d="M820 226H968" label="Redacted text" at={[862, 217]} />
          <Path d="M820 352H968" label="Email" at={[862, 343]} />
          <Path d="M820 380H938V454H968" />
          <Path d="M403 489V524H1190V95H1182" label="Call sound and picture" at={[1000, 529]} both />

          <Part x={2} y={60} title="Student's phone" lines={['Enquiry, chat, calls']} mark="Live" />
          <Part x={2} y={198} title="Cloudflare tunnel" lines={['Reaches the public page only']} mark="Live" />
          <Part x={2} y={312} title="Unregistered browser" lines={['No office certificate']} mark="Refused" />

          <Part x={298} y={198} title="Public entrance" lines={['Form, chat, signed webhooks']} mark="Live" />
          <Part x={298} y={312} title="Office entrance" lines={['Checks network and device', 'certificate on every request']} mark="Live" />
          <Part x={298} y={422} title="Registered staff browser" lines={['Sees masked contacts only']} mark="Live" />

          <Part x={610} y={70} title="CRM database" lines={['Masked contacts, audit chain']} mark="Live" />
          <Part x={610} y={196} title="CRM server" lines={['Roles, timeline, recovery,', 'risk rules, audit']} mark="Live" />
          <Part x={610} y={340} title="Contact broker" lines={['Holds the only vault key']} mark="Live" />
          <Part x={610} y={430} title="Vault" lines={['Encrypted contacts']} mark="Live" />

          <Part x={970} y={62} title="LiveKit Cloud" lines={['Voice and video calls']} mark={mark('livekit')} />
          <Part x={970} y={196} title="Gemini" lines={[ai.mode === 'rules' ? 'Office-only mode is on' : 'Writes the brief']} mark={gemini} />
          <Part x={970} y={318} title={local ? 'Local test mailbox' : 'Email provider'} lines={[local ? 'On this computer' : 'Test recipients only']} mark={mark('email')} />
          <Part x={970} y={422} title="WhatsApp, SMS, phone" lines={['Same signed webhook path']} mark="Simulated" />

          <Part x={2} y={564} w={285} title="Chatwoot" lines={['One inbox for real providers']} mark="Production path" />
          <Part x={304} y={564} w={285} title="Phone calls over SIP" lines={['Click to call, number hidden']} mark="Production path" />
          <Part x={606} y={564} w={285} title="Document search" lines={['Answers from college documents']} mark="Production path" />
          <Part x={908} y={564} w={285} title="Hardware-backed device keys" lines={['Certificates that cannot be copied']} mark="Production path" />
        </svg>
      </figure>
      <section>
        <h2 className="mb-2">What leaves the office</h2>
        <table className="max-w-[1100px]">
          <thead>
            <tr>
              <th>What</th>
              <th>Goes to</th>
              <th>Good to know</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>Sound and picture of calls</td>
              <td>LiveKit Cloud</td>
              <td>Every call passes through this outside provider. It sees "Counsellor" and "Student", never a name, number or email.</td>
            </tr>
            <tr>
              <td>Redacted message text</td>
              <td>Gemini, by Google</td>
              <td>Contacts, record numbers, student and staff names are removed first. A name EduCRM does not know, such as a parent's, can slip through. Now: {ai.note}</td>
            </tr>
            <tr>
              <td>The public page</td>
              <td>Cloudflare</td>
              <td>What a visitor types passes through the tunnel on its way in. The staff app is never on the tunnel.</td>
            </tr>
            <tr>
              <td>Email</td>
              <td>{local ? 'Nobody' : 'Your email provider'}</td>
              <td>{local ? 'Messages stay in a test mailbox on this computer.' : 'Only addresses on the test list are sent to.'} A real provider must see the address to deliver.</td>
            </tr>
            <tr>
              <td>WhatsApp, SMS and phone</td>
              <td>Nobody</td>
              <td>Simulated. No real message or call is made.</td>
            </tr>
          </tbody>
        </table>
      </section>
      <section>
        <h2 className="mb-2">What the marks mean</h2>
        <dl className="grid max-w-[1100px] grid-cols-[auto_1fr] gap-x-4 gap-y-1 [&>dt]:font-semibold">
          <dt>Live</dt>
          <dd>Running now. If a service stops answering, this page says so.</dd>
          <dt>Simulated</dt>
          <dd>A stand-in that uses the same path as a real provider.</dd>
          <dt>Production path</dt>
          <dd>Planned for a real college. Not built.</dd>
        </dl>
      </section>
    </div>
  )
}
