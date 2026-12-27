import '@fontsource-variable/bricolage-grotesque'
import '@fontsource-variable/source-sans-3'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useEffect, useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import './office.css'
import { Activity } from './Activity'
import { Architecture } from './Architecture'
import { call, message, Refusal, type CallStart, type LiveMessage, type Me } from './api'
import { CallPanel } from './CallPanel'
import { Cost } from './Cost'
import { cn } from './lib/utils'
import { Overview } from './Overview'
import { Pipeline } from './Pipeline'
import { Reviews, useReviews } from './Reviews'
import { Simulator } from './Simulator'
import { Students } from './Students'
import { FollowUps, useTasks } from './Tasks'
import { Team } from './Team'
import { Today } from './Today'
import { Button } from './ui/button'

const client = new QueryClient({
  defaultOptions: {
    // A refusal is an answer, so only retry when the server could not be reached. The live connection says when to read again.
    queries: { retry: (count, error) => !(error instanceof Refusal && error.status) && count < 2, refetchOnWindowFocus: false, staleTime: 30_000 },
  },
})

const ROLE = { counsellor: 'Counsellor', team_lead: 'Team lead', manager: 'Manager' }

function SignIn({ note, onDone }: { note: string; onDone: (me: Me) => void }) {
  const [problem, setProblem] = useState(note)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    setBusy(true)
    setProblem('')
    try {
      onDone(await call<Me>('/api/login', { username: form.get('username'), password: form.get('password') }))
    } catch (error) {
      setProblem(message(error))
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="page">
      <h1>Sign in to EduCRM</h1>
      <p className="note">This browser is a registered office device.</p>
      <form className="mt-5 grid gap-4" onSubmit={submit}>
        <label>
          Username
          <input name="username" autoComplete="username" required autoFocus />
        </label>
        <label>
          Password
          <input name="password" type="password" autoComplete="current-password" required />
        </label>
        {problem && (
          <p className="blocked" role="alert">
            {problem}
          </p>
        )}
        <Button disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</Button>
      </form>
    </main>
  )
}

function App() {
  const [me, setMe] = useState<Me | null | undefined>()
  const [note, setNote] = useState('')

  useEffect(() => {
    const out = (e: Event) => {
      const why = (e as CustomEvent<string>).detail
      setNote(why === 'Please sign in.' ? '' : why)
      setMe(null)
    }
    window.addEventListener('signed-out', out)
    call<Me>('/api/me').then(setMe, () => setMe((m) => m ?? null))
    return () => window.removeEventListener('signed-out', out)
  }, [])
  // Nothing one person saw may stay in memory for the next person at this desk.
  useEffect(() => {
    if (!me) client.clear()
  }, [me])

  if (me === undefined) return <main className="page">Checking this device…</main>
  if (me === null) return <SignIn key={note} note={note} onDone={setMe} />
  return <Desk me={me} onSignOut={() => setMe(null)} />
}

const TABS = {
  counsellor: ['Today', 'Students', 'Pipeline', 'Follow-ups', 'Activity', 'Simulator', 'Architecture'],
  team_lead: ['Team', 'Today', 'Students', 'Pipeline', 'Follow-ups', 'Needs review', 'Activity', 'Simulator', 'Architecture'],
  manager: ['Overview', 'Cost', 'Team', 'Today', 'Students', 'Pipeline', 'Needs review', 'Activity', 'Simulator', 'Architecture'],
}

const linked = () => location.hash.match(/^#student\/([0-9a-f-]{36})$/)?.[1] ?? null

function Desk({ me, onSignOut }: { me: Me; onSignOut: () => void }) {
  const [tab, setTab] = useState(linked() ? 'Students' : TABS[me.role][0])
  const [open, setOpen] = useState(linked)
  const [arrived, setArrived] = useState<string[]>([]) // New leads since this screen opened, newest first.
  const [wrote, setWrote] = useState<{ id: string; name: string } | null>(null) // The last student who wrote.
  const [session, setSession] = useState<CallStart | null>(null)
  const { data: tasks } = useTasks(1)
  const { data: reviews } = useReviews(me.role !== 'counsellor')

  // The server closes this connection the moment the session is locked or the device is revoked.
  useEffect(() => {
    let socket: WebSocket
    let retry: ReturnType<typeof setTimeout>
    const connect = () => {
      socket = new WebSocket(`wss://${location.host}/api/live`)
      // Catch up on anything missed while disconnected.
      socket.onopen = () => void client.invalidateQueries({ queryKey: ['leads'] })
      socket.onmessage = (e) => {
        const news: LiveMessage = JSON.parse(e.data)
        window.dispatchEvent(new CustomEvent('live', { detail: news }))
        if (news.type === 'changed') void client.invalidateQueries({ queryKey: ['leads', 'team'] })
        if (news.type !== 'leads') return
        if (news.new && news.student) setArrived((old) => [news.student!, ...old])
        void client.invalidateQueries({ queryKey: ['leads'] })
        if (news.wrote && news.student) setWrote({ id: news.student, name: news.wrote })
      }
      socket.onclose = () => {
        call('/api/me').catch(() => {}) // Shows the sign-in page if that is why it closed.
        retry = setTimeout(connect, 3000)
      }
    }
    connect()
    return () => {
      clearTimeout(retry)
      socket.onclose = null
      socket.close()
    }
  }, [])

  useEffect(() => {
    if (!wrote) return
    const hide = setTimeout(() => setWrote(null), 12_000)
    return () => clearTimeout(hide)
  }, [wrote])

  // The address names the open student by record number, so a colleague can be sent there. The server still decides who may look.
  useEffect(() => {
    history.replaceState(null, '', open ? `#student/${open}` : location.pathname)
  }, [open])
  useEffect(() => () => history.replaceState(null, '', location.pathname), [])
  useEffect(() => {
    const follow = () => {
      const id = linked()
      if (!id) return
      setOpen(id)
      setTab((t) => (t === 'Today' ? t : 'Students'))
    }
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])

  const show = (id: string) => {
    setWrote(null)
    setOpen(id)
    setTab('Students')
  }
  return (
    <div className="flex h-dvh flex-col">
      <header className="flex items-center gap-4 border-b bg-card px-4 py-1.5">
        <strong className="font-display text-xl">EduCRM</strong>
        <nav aria-label="Main" className="flex flex-1 gap-1">
          {TABS[me.role].map((t) => (
            <button
              key={t}
              aria-current={t === tab ? 'page' : undefined}
              onClick={() => setTab(t)}
              className={cn('cursor-pointer border-b-2 border-transparent px-2.5 py-1.5 whitespace-nowrap hover:bg-accent', t === tab && 'border-primary font-semibold text-primary')}
            >
              {t}
              {t === 'Needs review' && !!reviews?.length && ` (${reviews.length})`}
              {t === 'Follow-ups' && !!tasks?.overdue && ` (${tasks.overdue} late)`}
            </button>
          ))}
        </nav>
        <span className="text-right text-sm leading-tight whitespace-nowrap">
          {me.name}, {ROLE[me.role]}
          <span className="note block">on {me.device}</span>
        </span>
        <Button variant="outline" size="sm" onClick={() => call('/api/logout', {}).then(onSignOut, () => {})}>
          Sign out
        </Button>
      </header>
      <div role="status">
        {wrote && !((tab === 'Students' || tab === 'Today') && open === wrote.id) && (
          <p className="flex items-center gap-3 border-b bg-accent px-4 py-1.5">
            <span>
              New message from <strong>{wrote.name}</strong>
            </span>
            <Button size="sm" onClick={() => show(wrote.id)}>
              Open
            </Button>
          </p>
        )}
      </div>
      <main className="flex min-h-0 flex-1 flex-col">
        {tab === 'Today' && <Today me={me} open={open} setOpen={setOpen} arrived={arrived} onCall={setSession} inCall={!!session} />}
        {tab === 'Follow-ups' && <FollowUps me={me} open={show} />}
        {tab === 'Students' && <Students me={me} open={open} setOpen={setOpen} arrived={arrived} onCall={setSession} inCall={!!session} />}
        {tab === 'Pipeline' && <Pipeline me={me} open={show} arrived={arrived} />}
        {tab === 'Needs review' && <Reviews open={show} />}
        {tab === 'Overview' && <Overview />}
        {tab === 'Cost' && <Cost />}
        {tab === 'Team' && <Team open={show} />}
        {tab === 'Architecture' && <Architecture />}
        {tab === 'Simulator' && <Simulator open={show} />}
        {tab === 'Activity' && <Activity me={me} />}
      </main>
      {session && <CallPanel key={session.id} session={session} onClose={() => setSession(null)} />}
    </div>
  )
}

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={client}>
    <App />
  </QueryClientProvider>,
)
