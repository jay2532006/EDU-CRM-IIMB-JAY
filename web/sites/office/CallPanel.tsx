import { lazy, Suspense, useEffect, useState } from 'react'
import { call, message, type CallStart } from './api'
import { Blocked } from './parts'
import { Button } from './ui/button'

const CallRoom = lazy(() => import('../CallRoom'))

/** Stays open while the counsellor moves between screens. */
export function CallPanel({ session, onClose }: { session: CallStart; onClose: () => void }) {
  const [said, setSaid] = useState('')
  const [problem, setProblem] = useState('')
  const end = () => {
    void call(`/api/calls/${session.id}/end`, {}).catch(() => {}) // Closing the room also ends the student's side.
    onClose()
  }
  useEffect(() => {
    const leaving = () => void fetch(`/api/calls/${session.id}/end`, { method: 'POST', keepalive: true })
    window.addEventListener('pagehide', leaving)
    return () => window.removeEventListener('pagehide', leaving)
  }, [session.id])

  return (
    <section aria-label={`Call with ${session.name}`} className="fixed right-3 bottom-3 z-40 flex h-[27rem] w-[25rem] flex-col border bg-card shadow-xl">
      <header className="flex items-center gap-2 border-b px-3 py-2">
        <strong className="flex-1 truncate">{session.name}</strong>
        {session.via === 'webchat' && (
          <Button
            variant="outline"
            size="sm"
            onClick={() =>
              call(`/api/calls/${session.id}/invite`, {}).then(
                () => {
                  setProblem('')
                  setSaid('Invited again.')
                },
                (e) => setProblem(message(e)),
              )
            }
          >
            Invite again
          </Button>
        )}
        <Button size="sm" className="bg-foreground hover:bg-foreground/85" onClick={end}>
          End call
        </Button>
      </header>
      {said && !problem && (
        <p role="status" className="px-3 py-1 text-sm text-primary">
          {said}
        </p>
      )}
      {problem && <Blocked>{problem}</Blocked>}
      <Suspense fallback={<p className="p-3">Opening the call…</p>}>
        <div className="grid min-h-0 flex-1 grid-cols-[minmax(0,1fr)]">
          <CallRoom session={session} onLeave={end} leaveButton={false} />
        </div>
      </Suspense>
    </section>
  )
}
