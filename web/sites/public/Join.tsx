import { lazy, Suspense, useState } from 'react'
import type { Session } from '../CallRoom'
import { post, text } from './api'

const CallRoom = lazy(() => import('../CallRoom'))

// The secret arrives after "#", so no server or proxy ever logs it. Drop it from the address bar at once.
const secret = location.hash.slice(1)
history.replaceState(null, '', location.pathname)

/** The page behind a call link sent by email, WhatsApp or SMS. */
export function Join() {
  const [session, setSession] = useState<Session | null>(null)
  const [left, setLeft] = useState(false)
  const [problem, setProblem] = useState(secret ? '' : 'This link is incomplete. Open it again from the message you received.')

  if (session && !left) return <Room session={session} onLeave={() => setLeft(true)} />
  return (
    <main className="page">
      <h1>{left ? 'You left the call' : 'Join your counsellor'}</h1>
      {problem && (
        <p className="blocked" role="alert">
          {problem}
        </p>
      )}
      {!left && !problem && (
        <>
          <p>Your browser will ask to use your microphone, and your camera for a video call. This link works once.</p>
          <button onClick={() => post<Session>('join', { secret }).then(setSession, (e) => setProblem(text(e)))}>Join call</button>
        </>
      )}
      <p className="note">Media via LiveKit Cloud</p>
    </main>
  )
}

export const Room = (props: { session: Session; onLeave: () => void }) => (
  <Suspense fallback={<main className="page">Loading the call…</main>}>
    <CallRoom {...props} />
  </Suspense>
)
