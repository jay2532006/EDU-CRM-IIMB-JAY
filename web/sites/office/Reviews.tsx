import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { call, day, time, type Review, type Student } from './api'
import { Problem, Tags } from './parts'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

export const useReviews = (enabled: boolean) => useQuery({ queryKey: ['leads', 'reviews'], queryFn: () => call<Review[]>('/api/reviews'), enabled })

export function Reviews({ open }: { open: (id: string) => void }) {
  const client = useQueryClient()
  const { data, error } = useReviews(true)
  const decide = useMutation({
    mutationFn: (d: { review: Review; verdict: 'same' | 'different'; student?: string }) => call(`/api/reviews/${d.review.id}/${d.verdict}`, { student_id: d.student ?? null }),
    onSettled: () => client.invalidateQueries({ queryKey: ['leads'] }),
  })
  return (
    <div className="grid content-start gap-4 overflow-y-auto p-5">
      <div>
        <h1>Needs review</h1>
        <p className="max-w-[70ch] text-muted-foreground">
          These leads share a phone number or email with another student. A parent often gives one number for two children, so EduCRM never joins records by itself.
        </p>
      </div>
      <Problem error={error ?? decide.error} />
      {!data && !error && <p className="text-muted-foreground">Loading…</p>}
      {data?.length === 0 && <p>Nothing to review. Leads that share a contact will appear here.</p>}
      {data?.map((review) => (
        <article key={review.id} aria-label={review.student.name} className="grid max-w-4xl gap-3 border bg-card p-4">
          <div className="flex items-start justify-between gap-4">
            <Person student={review.student} open={open} note={`New lead, ${day(review.at)}, ${time(review.at)}`} />
            <Button variant="outline" disabled={decide.isPending} onClick={() => decide.mutate({ review, verdict: 'different' })}>
              Different people
            </Button>
          </div>
          <h3 className="text-sm text-muted-foreground">Shares a contact with</h3>
          {review.matches.map((m) => (
            <div key={m.id} className="flex items-start justify-between gap-4 border-t pt-3">
              <Person student={m} open={open} note={m.id === review.suggested ? 'Same name, so probably the same person' : 'Different name, so possibly family'} suggested={m.id === review.suggested} />
              <Button variant={m.id === review.suggested ? 'default' : 'outline'} disabled={decide.isPending} onClick={() => decide.mutate({ review, verdict: 'same', student: m.id })}>
                Same person, join them
              </Button>
            </div>
          ))}
          {review.hidden > 0 && <p className="border-t pt-3 text-muted-foreground">{review.hidden === 1 ? 'One match belongs' : `${review.hidden} matches belong`} to another team. Ask a manager to decide.</p>}
        </article>
      ))}
    </div>
  )
}

const Person = ({ student, open, note, suggested }: { student: Student; open: (id: string) => void; note: string; suggested?: boolean }) => (
  <div>
    <p className="flex flex-wrap items-center gap-2">
      <button className="cursor-pointer font-semibold text-primary underline underline-offset-3" onClick={() => open(student.id)}>
        {student.name}
      </button>
      {suggested && <Badge variant="outline">Suggested</Badge>}
      <Tags student={student} />
    </p>
    <p>
      {student.course}, {student.phone ?? 'no phone'}, {student.email ?? 'no email'}
    </p>
    <p className="text-sm text-muted-foreground">
      {note}. {student.counsellor ? `With ${student.counsellor}` : 'Nobody assigned'}.
    </p>
  </div>
)
