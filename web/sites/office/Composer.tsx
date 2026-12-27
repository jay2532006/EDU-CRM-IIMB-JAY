import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Phone, Video } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { call, message, type Adapter, type CallStart, type Channel, type Draft, type StudentRecord } from './api'
import { Blocked, CHANNEL, Problem } from './parts'
import { Badge } from './ui/badge'
import { Button } from './ui/button'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle } from './ui/dialog'
import { Textarea } from './ui/textarea'

export const useAdapters = () => useQuery({ queryKey: ['channels'], queryFn: () => call<Adapter[]>('/api/channels') })

/** What is not real about a channel, in the words the timeline also uses. */
export const tagOf = (adapters: Adapter[] | undefined, channel: Channel) => {
  const adapter = adapters?.find((a) => a.channels.includes(channel))
  return adapter?.simulated ? 'Simulated' : adapter?.adapter === 'mailpit' ? 'Local test mailbox' : null
}

const WAYS = ['webchat', 'whatsapp', 'sms', 'email'] as const
type Way = (typeof WAYS)[number] | 'note'

/** One box for every reply and for notes, so a message is written the same way on each channel. */
export function Composer({ student, lastInbound, draft }: { student: StudentRecord; lastInbound?: Channel; draft: Draft | null }) {
  const client = useQueryClient()
  const { data: adapters } = useAdapters()
  const [chosen, setChosen] = useState<Way | null>(null)
  const [text, setText] = useState('')
  // Answer where the student last wrote, if that is allowed.
  const best = WAYS.find((w) => w === lastInbound && !student.blocked[w]) ?? WAYS.find((w) => !student.blocked[w]) ?? 'note'
  const way = chosen ?? best
  // A draft never replaces what somebody already typed.
  useEffect(() => {
    if (!draft) return
    if (draft.channel) setChosen(draft.channel)
    setText((typed) => (typed.trim() ? typed : draft.text))
  }, [draft])
  const why = way === 'note' ? null : student.blocked[way]
  const tag = tagOf(adapters, way)

  const send = useMutation({
    mutationFn: ({ way, text }: { way: Way; text: string }): Promise<{ contacts_hidden: number; status?: string; why?: string | null }> =>
      way === 'note'
        ? call(`/api/students/${student.id}/notes`, { text })
        : call(`/api/students/${student.id}/messages`, { channel: way, text }),
    // The box empties at once, so the next message can be typed while this one is on its way. A failed one comes back.
    onMutate: ({ way }) => {
      setText('')
      setChosen(way)
    },
    onError: (_, { text }) => setText((typed) => typed || text),
    onSettled: () => client.invalidateQueries({ queryKey: ['leads'] }),
  })
  const sent = send.data
  const failed = sent?.status === 'blocked' || sent?.status === 'failed'

  return (
    <form
      className="grid gap-2"
      onSubmit={(e: FormEvent) => {
        e.preventDefault()
        if (text.trim() && !why) send.mutate({ way, text })
      }}
    >
      <fieldset className="flex flex-wrap items-center gap-1.5">
        <legend className="sr-only">Reply by</legend>
        {[...WAYS, 'note' as const].map((w) => {
          const { icon: Icon, label } = CHANNEL[w]
          return (
            <label
              key={w}
              className="relative flex cursor-pointer items-center gap-1.5 rounded-sm border bg-card px-2.5 py-1 font-normal has-checked:border-primary has-checked:bg-accent has-checked:font-semibold has-focus-visible:outline-3 has-focus-visible:outline-ring"
            >
              <input type="radio" name="way" className="sr-only" checked={w === way} onChange={() => {
                  setChosen(w)
                  send.reset()
                }} />
              <Icon aria-hidden className="size-4" />
              <span className={w !== 'note' && student.blocked[w] ? 'text-muted-foreground line-through' : undefined}>{label}</span>
              {w === way && tag && <Badge variant="outline">{tag}</Badge>}
            </label>
          )
        })}
      </fieldset>
      {why ? (
        <Blocked>{why}</Blocked>
      ) : (
        <div className="flex items-end gap-2">
          <Textarea
            aria-label={way === 'note' ? 'Note for the team' : `Message by ${CHANNEL[way].label}`}
            placeholder={way === 'note' ? 'Only staff see this note' : `Write to ${student.name.split(' ')[0]}`}
            value={text}
            onChange={(e) => setText(e.target.value)}
            maxLength={1000}
            className="field-sizing-content max-h-40 min-h-10 flex-1"
          />
          <Button variant={way === 'note' ? 'outline' : 'default'} disabled={!text.trim() || send.isPending}>
            {way === 'note' ? 'Save note' : 'Send'}
          </Button>
        </div>
      )}
      {failed && <Blocked>{sent?.why ?? 'The message was not delivered.'}</Blocked>}
      {sent && sent.contacts_hidden > 0 && !text && (
        <p role="status" className="text-sm text-primary">
          A phone number or email in that text went out hidden. {way === 'note' && 'It is safe in the vault.'}
        </p>
      )}
      <Problem error={send.error} />
    </form>
  )
}

/** Voice or video. The student needs a way to receive the invitation: their open chat, or a link by email. */
export function CallButtons({ student, onStart, busy }: { student: StudentRecord; onStart: (c: CallStart) => void; busy: boolean }) {
  const { data: adapters } = useAdapters()
  const [kind, setKind] = useState<'call' | 'video' | null>(null)
  const [problem, setProblem] = useState('')
  const [starting, setStarting] = useState(false)
  const ways = ['webchat', 'email'] as const
  const first = ways.find((w) => !student.blocked[w])
  const why = kind && student.blocked[kind]

  async function start(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const via = new FormData(e.currentTarget).get('via')
    setStarting(true)
    setProblem('')
    try {
      const started = await call<Omit<CallStart, 'via' | 'name'>>(`/api/students/${student.id}/calls`, { kind, via })
      onStart({ ...started, via: via as CallStart['via'], name: student.name })
      setKind(null)
    } catch (error) {
      setProblem(message(error))
    }
    setStarting(false)
  }

  return (
    <>
      {(['call', 'video'] as const).map((k) => {
        const Icon = k === 'call' ? Phone : Video
        return (
          <Button
            key={k}
            variant="outline"
            size="sm"
            disabled={busy}
            title={busy ? 'End your open call first' : undefined}
            onClick={() => {
              setProblem('')
              setKind(k)
            }}
          >
            <Icon aria-hidden /> {k === 'call' ? 'Voice call' : 'Video call'}
          </Button>
        )
      })}
      <Dialog open={!!kind} onOpenChange={(open) => !open && setKind(null)}>
        <DialogContent>
          <DialogTitle>
            {kind === 'video' ? 'Video call' : 'Voice call'} with {student.name}
          </DialogTitle>
          <DialogDescription>The call opens in the browser on both sides, so no phone number is used. The invitation works once, for 15 minutes.</DialogDescription>
          {why ? (
            <Blocked>{why}</Blocked>
          ) : (
            <form className="grid gap-3" onSubmit={start}>
              <fieldset className="grid gap-2">
                <legend className="mb-1 font-semibold">Send the invitation by</legend>
                {ways.map((w) => (
                  <label key={w} className="flex items-baseline gap-2 font-normal">
                    <input type="radio" name="via" value={w} required defaultChecked={w === first} disabled={!!student.blocked[w]} className="m-0 inline w-auto" />
                    <span>
                      {CHANNEL[w].label} {tagOf(adapters, w) && <Badge variant="outline">{tagOf(adapters, w)}</Badge>}
                      {student.blocked[w] && <span className="block text-sm text-muted-foreground">{student.blocked[w]}</span>}
                    </span>
                  </label>
                ))}
              </fieldset>
              {problem && <Blocked>{problem}</Blocked>}
              <div className="flex justify-end gap-2">
                <DialogClose asChild>
                  <Button type="button" variant="outline">
                    Cancel
                  </Button>
                </DialogClose>
                <Button disabled={!first || starting}>{starting ? 'Starting…' : 'Invite and join'}</Button>
              </div>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}
