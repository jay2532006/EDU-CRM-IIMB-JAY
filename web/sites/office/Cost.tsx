import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { call } from './api'
import { Bar, Problem } from './parts'
import { Badge } from './ui/badge'
import { Button } from './ui/button'

type Assumption = { key: string; label: string; unit: string; value: number; default: number; least: number; top: number }
type Level = { level: 'low' | 'medium' | 'high'; minutes: number; lines: Record<string, number>; total: number; calls: { phone: number; now: number; browser: number } }
type Sheet = { gst: number; levels: Level[]; assumptions: Assumption[]; published: { label: string; price: string; by: string }[] }

const LEVEL = { low: 'Low use', medium: 'Medium use', high: 'High use' }

export function Cost() {
  const client = useQueryClient()
  const { data, error } = useQuery({ queryKey: ['cost'], queryFn: () => call<Sheet>('/api/cost') })
  const [gst, setGst] = useState(false)
  const save = useMutation({
    mutationFn: (body: { key?: string; value?: number }) => call<Sheet>('/api/cost', body),
    onSuccess: (sheet) => client.setQueryData(['cost'], sheet),
  })
  if (!data) return <div className="p-5">{error ? <Problem error={error} /> : <p>Working out the cost…</p>}</div>

  const rupees = (amount: number) => `₹${(amount * (gst ? 1 + data.gst / 100 : 1)).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`
  const middle = data.levels[1]
  const saved = middle.calls.phone - middle.calls.browser
  const changed = data.assumptions.some((a) => a.value !== a.default)
  return (
    <div className="grid content-start gap-x-10 gap-y-6 overflow-y-auto p-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <div className="grid content-start gap-6">
        <section aria-label="Cost per seat">
          <div className="flex items-baseline justify-between gap-4">
            <h1>Cost per counsellor seat, per month</h1>
            <label className="flex shrink-0 items-center gap-2 font-normal">
              <input type="checkbox" className="m-0 inline w-auto" checked={gst} onChange={(e) => setGst(e.target.checked)} />
              Add {data.gst}% GST
            </label>
          </div>
          <p className="mb-3 max-w-[70ch] text-muted-foreground">
            An estimate for a real college with real providers. In this demo WhatsApp, SMS and phone calls are simulated and cost nothing.
          </p>
          <table className="[&_td:not(:first-child)]:text-right [&_th:not(:first-child)]:text-right">
            <thead>
              <tr>
                <th>
                  <span className="sr-only">Part</span>
                </th>
                {data.levels.map((l) => (
                  <th key={l.level}>
                    {LEVEL[l.level]}
                    <span className="block text-sm font-normal">{l.minutes.toLocaleString('en-IN')} call minutes</span>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {Object.keys(middle.lines).map((line) => (
                <tr key={line}>
                  <td>{line}</td>
                  {data.levels.map((l) => (
                    <td key={l.level}>{rupees(l.lines[line])}</td>
                  ))}
                </tr>
              ))}
              <tr className="font-display text-xl font-bold">
                <td>{gst ? 'Total with GST' : 'Total before GST'}</td>
                {data.levels.map((l) => (
                  <td key={l.level}>{rupees(l.total)}</td>
                ))}
              </tr>
            </tbody>
          </table>
        </section>
        <section aria-label="Phone or browser">
          <h2>What browser calls save</h2>
          <p className="mb-2">
            {saved > 0
              ? `At medium use, calling in the browser instead of by phone saves up to ${rupees(saved)} per seat each month.`
              : 'With these numbers, browser calls do not save money.'}
          </p>
          <dl className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-4 gap-y-1.5">
            {(
              [
                ['All by phone', middle.calls.phone],
                ['As set now', middle.calls.now],
                ['All in the browser', middle.calls.browser],
              ] as const
            ).map(([label, amount]) => (
              <div key={label} className="contents">
                <dt>{label}</dt>
                <dd>
                  <Bar value={amount} of={Math.max(...Object.values(middle.calls))} label={rupees(amount)} />
                </dd>
              </div>
            ))}
          </dl>
        </section>
        <section aria-label="Published rates">
          <h2 className="mb-2">Prices from the providers</h2>
          <table>
            <tbody>
              {data.published.map((p) => (
                <tr key={p.label}>
                  <td>{p.label}</td>
                  <td>{p.price}</td>
                  <td className="whitespace-nowrap">
                    <Badge variant="outline">Published rate</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="mt-1 text-sm text-muted-foreground">Read from the pages of Meta, Google and LiveKit on 27 Dec 2026.</p>
        </section>
      </div>
      <section aria-label="Assumptions">
        <div className="mb-2 flex items-center justify-between gap-4">
          <h2>Our assumptions</h2>
          <Button size="sm" variant="outline" disabled={!changed || save.isPending} onClick={() => save.mutate({})}>
            Restore defaults
          </Button>
        </div>
        <p className="mb-2 text-muted-foreground">Change a number to match your college. The cost updates when you leave the field.</p>
        <Problem error={save.error} />
        <table>
          <tbody>
            {data.assumptions.map((a) => (
              <tr key={a.key}>
                <td className="align-middle!">
                  <label htmlFor={a.key} className="font-normal">
                    {a.label} <span className="text-sm text-muted-foreground">({a.unit})</span>
                  </label>
                </td>
                <td className="w-32 py-1!">
                  <input
                    id={a.key}
                    key={a.value}
                    type="number"
                    step="any"
                    min={a.least}
                    max={a.top}
                    defaultValue={a.value}
                    className="m-0 py-1 text-right"
                    onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
                    onBlur={(e) => {
                      const field = e.currentTarget
                      if (field.value === '') field.value = String(a.value)
                      else if (Number(field.value) !== a.value) save.mutate({ key: a.key, value: Number(field.value) }, { onError: () => (field.value = String(a.value)) })
                    }}
                  />
                </td>
                <td className="w-px whitespace-nowrap align-middle!">
                  <Badge variant="outline">Assumption</Badge>
                  {a.value !== a.default && <span className="block text-sm text-muted-foreground">Was {a.default.toLocaleString('en-IN')}</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  )
}
