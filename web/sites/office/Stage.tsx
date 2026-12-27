import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { call, message, STAGES, type Stage, type Student } from './api'
import { Button } from './ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from './ui/dialog'

/** Moves leads between stages. Asks for a reason before a lead is marked lost. Render `dialog` once. */
export function useMove(onProblem: (text: string) => void) {
  const client = useQueryClient()
  const [losing, setLosing] = useState<Student | null>(null)
  const save = useMutation({
    mutationFn: (m: { student: Student; to: Stage; reason?: string }) =>
      call<Student>(`/api/students/${m.student.id}/stage`, { expected: m.student.stage, to: m.to, reason: m.reason ?? '' }),
    onSuccess: () => {
      setLosing(null)
      onProblem('')
    },
    onError: (e) => {
      setLosing(null)
      onProblem(message(e))
    },
    // After a refusal too: someone else may have moved it.
    onSettled: () => client.invalidateQueries({ queryKey: ['leads'] }),
  })
  const move = (student: Student, to: Stage) => {
    if (to === student.stage) return
    if (to === 'Lost') setLosing(student)
    else save.mutate({ student, to })
  }
  const dialog = (
    <Dialog open={!!losing} onOpenChange={(open) => !open && setLosing(null)}>
      <DialogContent>
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (losing) save.mutate({ student: losing, to: 'Lost', reason: String(new FormData(e.currentTarget).get('reason')) })
          }}
        >
          <DialogHeader>
            <DialogTitle>Mark {losing?.name} as lost?</DialogTitle>
            <DialogDescription>The reason stays on the timeline. You can move the lead back later.</DialogDescription>
          </DialogHeader>
          <label>
            Why was this lead lost?
            <input name="reason" required minLength={5} maxLength={200} autoComplete="off" />
          </label>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setLosing(null)}>
              Keep the lead
            </Button>
            <Button disabled={save.isPending}>Mark as lost</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
  return { move, dialog, busy: save.isPending }
}

export const StageSelect = ({ student, move, disabled, className }: { student: Student; move: (s: Student, to: Stage) => void; disabled?: boolean; className?: string }) => (
  <select aria-label={`Stage of ${student.name}`} value={student.stage} disabled={disabled} className={className} onChange={(e) => move(student, e.target.value as Stage)}>
    {STAGES.map((s) => (
      <option key={s}>{s}</option>
    ))}
  </select>
)
