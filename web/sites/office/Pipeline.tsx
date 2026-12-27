import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { call, message, type Me, type Stage, type Student } from './api'
import { cn } from './lib/utils'
import { Blocked, Problem, Tags } from './parts'
import { StageSelect, useMove } from './Stage'
import { Button } from './ui/button'

type Column = { stage: Stage; total: number; students: Student[] }

export function Pipeline({ me, open, arrived }: { me: Me; open: (id: string) => void; arrived: string[] }) {
  const client = useQueryClient()
  const [problem, setProblem] = useState('')
  const [dragged, setDragged] = useState<Student | null>(null)
  const [over, setOver] = useState<Stage | null>(null)
  const { move, dialog, busy } = useMove(setProblem)
  const { data: columns, error } = useQuery({ queryKey: ['leads', 'pipeline'], queryFn: () => call<Column[]>('/api/pipeline') })

  // Extra cards stay until the board is read again.
  const more = async (column: Column) => {
    try {
      const [next] = await call<Column[]>(`/api/pipeline?stage=${column.stage}&page=${column.students.length / 25 + 1}`)
      client.setQueryData<Column[]>(['leads', 'pipeline'], (old) =>
        old?.map((c) => (c.stage === next.stage ? { ...next, students: [...c.students, ...next.students.filter((s) => !c.students.some((o) => o.id === s.id))] } : c)),
      )
    } catch (e) {
      setProblem(message(e))
    }
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-3 p-4">
      <div className="flex items-baseline gap-4">
        <h1>Pipeline</h1>
        <p className="text-muted-foreground">Drag a card to another stage, or use the list on the card.</p>
      </div>
      {problem && <Blocked>{problem}</Blocked>}
      <Problem error={error} />
      {!columns && !error && <p className="text-muted-foreground">Loading the pipeline…</p>}
      <div className="grid min-h-0 flex-1 auto-cols-[minmax(11.5rem,1fr)] grid-flow-col gap-2 overflow-x-auto">
        {columns?.map((column) => (
          <section
            key={column.stage}
            aria-label={column.stage}
            className={cn('flex min-h-0 flex-col border-t-2 bg-secondary/50', over === column.stage && 'border-t-primary bg-accent')}
            onDragOver={(e) => {
              if (!dragged) return
              e.preventDefault()
              setOver(column.stage)
            }}
            onDragLeave={() => setOver(null)}
            onDrop={(e) => {
              e.preventDefault()
              setOver(null)
              if (dragged) move(dragged, column.stage)
              setDragged(null)
            }}
          >
            <h2 className="flex justify-between px-2 py-1.5 text-base">
              {column.stage} <span className="font-sans font-normal text-muted-foreground">{column.total}</span>
            </h2>
            <ul className="grid min-h-0 flex-1 content-start gap-1.5 overflow-y-auto px-1.5 pb-2">
              {column.students.map((s) => (
                <li
                  key={s.id}
                  draggable={!busy}
                  onDragStart={() => setDragged(s)}
                  onDragEnd={() => {
                    setDragged(null)
                    setOver(null)
                  }}
                  className={cn('grid cursor-grab gap-1 border bg-card p-2', dragged?.id === s.id && 'opacity-50', arrived.includes(s.id) && 'animate-arrive')}
                >
                  <button className="cursor-pointer text-left leading-tight font-semibold hover:underline" onClick={() => open(s.id)}>
                    {s.name}
                  </button>
                  <span className="text-sm leading-tight text-muted-foreground">
                    {s.course}
                    {me.role !== 'counsellor' && `, ${s.counsellor ?? 'unassigned'}`}
                  </span>
                  <span className="flex flex-wrap gap-1 empty:hidden">
                    <Tags student={s} />
                  </span>
                  <StageSelect student={s} move={move} disabled={busy} className="border-border py-0.5 text-sm" />
                </li>
              ))}
              {column.total === 0 && <li className="px-1 text-sm text-muted-foreground">No leads here.</li>}
              {column.students.length < column.total && (
                <li>
                  <Button variant="outline" size="sm" className="w-full" onClick={() => more(column)}>
                    Show more
                  </Button>
                </li>
              )}
            </ul>
          </section>
        ))}
      </div>
      {dialog}
    </div>
  )
}
