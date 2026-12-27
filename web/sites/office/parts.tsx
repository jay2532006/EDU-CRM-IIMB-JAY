import { DoorOpen, Globe, Mail, MessageCircle, MessageSquareText, Phone, StickyNote, Video, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { message, type Channel, type Student } from './api'
import { Badge } from './ui/badge'

export const CHANNEL: Record<Channel, { label: string; icon: LucideIcon }> = {
  webchat: { label: 'Web chat', icon: Globe },
  whatsapp: { label: 'WhatsApp', icon: MessageCircle },
  call: { label: 'Call', icon: Phone },
  sms: { label: 'SMS', icon: MessageSquareText },
  email: { label: 'Email', icon: Mail },
  video: { label: 'Video', icon: Video },
  walkin: { label: 'Walk-in', icon: DoorOpen },
  note: { label: 'Note', icon: StickyNote },
}

export const Blocked = ({ children }: { children: ReactNode }) => (
  <p className="blocked" role="alert">
    {children}
  </p>
)
export const Problem = ({ error }: { error: unknown }) => (error ? <Blocked>{message(error)}</Blocked> : null)

export const Tags = ({ student }: { student: Student }) => (
  <>
    {student.is_minor && <Badge variant="outline">Under 18</Badge>}
    {student.is_provisional && <Badge variant="outline">Contact not verified</Badge>}
  </>
)

/** One length, always with its number beside it. */
export const Bar = ({ value, of, label }: { value: number; of: number; label: string }) => (
  <span className="flex items-center gap-2">
    <span aria-hidden className="h-2.5 min-w-0 flex-1 bg-secondary">
      <span className="block h-full rounded-r-xs bg-primary" style={{ width: `${of ? Math.min(100, (value / of) * 100) : 0}%` }} />
    </span>
    <span className="min-w-16 shrink-0 text-right whitespace-nowrap">{label}</span>
  </span>
)
