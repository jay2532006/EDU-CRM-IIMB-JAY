import { expect, test } from '@playwright/test'
import { OFFICE, resetDemo, SHOTS, signIn } from './desk'

test.beforeAll(resetDemo)

test('a lead is recovered, a promise becomes a task, and the risk rules lock a session', async ({ browser }) => {
  const manager = await signIn(browser, 'manager-desk', 'meera')
  await manager.getByRole('button', { name: 'Overview' }).click()
  const priya = await signIn(browser, 'front-desk-1', 'priya')
  await priya.getByRole('button', { name: 'Today', exact: true }).click()

  // Exactly three, worst first, with reasons in plain words.
  await expect(priya.getByRole('heading', { name: '3 admissions about to be lost' })).toBeVisible()
  const queue = priya.getByRole('region', { name: 'Priority' })
  const rows = queue.locator('ul').first().locator(':scope > li')
  for (const [n, name, points] of [[0, 'Rahul Sharma', '55'], [1, 'Ananya Verma', '35'], [2, 'Riya Patel', '30']] as const) {
    await expect(rows.nth(n)).toContainText(name)
    await expect(rows.nth(n)).toContainText(points)
  }

  // One click opens the worst one, with a channel chosen and a draft. Nothing is sent yet.
  await priya.getByRole('button', { name: 'Recover now' }).click()
  const box = priya.getByLabel('Message by WhatsApp')
  await expect(box).toHaveValue(/^Hello Rahul, I am sorry I did not call you on \w+ as promised\. You asked about the scholarship\./)
  const brief = priya.getByRole('region', { name: 'Brief' })
  await expect(brief.getByText('Basic summary').or(brief.getByText('AI brief by Gemini'))).toBeVisible()
  await priya.screenshot({ path: `${SHOTS}/today.png` })
  await priya.setViewportSize({ width: 1920, height: 1080 })
  await priya.screenshot({ path: `${SHOTS}/today-1920.png` })
  await priya.setViewportSize({ width: 1366, height: 768 })

  // A line of the brief opens the message it came from.
  await brief.getByRole('button', { name: /call you tomorrow at 4 PM/ }).click()
  await expect(priya.locator('li:focus')).toContainText("I'll call you tomorrow at 4 PM about the scholarship.")

  // Sending it is what recovers the lead. The new promise becomes a task with the right time.
  await box.fill("Hello Rahul, I am sorry I missed our call. I'll call you tomorrow at 5 about the scholarship.")
  await priya.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(priya.getByRole('heading', { name: '2 admissions about to be lost' })).toBeVisible()
  await expect(priya.getByText('Recovered today: 1')).toBeVisible()
  await brief.getByRole('button', { name: /^Make a task for .*5:00 pm$/i }).click()
  await expect(brief.getByLabel('Task')).toHaveValue('Call about the scholarship')
  await priya.screenshot({ path: `${SHOTS}/task.png` })
  await brief.getByRole('button', { name: 'Save task' }).click()
  await expect(brief.getByText(/Task: .*5:00 pm/i)).toBeVisible()
  await priya.getByRole('button', { name: /^Follow-ups/ }).click()
  await expect(priya.getByRole('row', { name: /Rahul Sharma/ })).toHaveCount(2)
  await priya.getByRole('row', { name: /Overdue/ }).getByRole('button', { name: 'Done' }).click()
  await expect(priya.getByRole('row', { name: /Overdue/ })).toHaveCount(0)
  await priya.screenshot({ path: `${SHOTS}/followups.png` })

  // An export and two links to other people's students: locked, and the manager sees why at once.
  const strangers = await manager.evaluate(async () => {
    const post = (name: string) => fetch('/api/students/search', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }) }).then((r) => r.json())
    return (await post('')).students.filter((s: { counsellor: string }) => s.counsellor && s.counsellor !== 'Priya Singh').slice(0, 2).map((s: { id: string }) => s.id)
  })
  await priya.getByRole('button', { name: 'Students', exact: true }).click()
  await priya.getByRole('button', { name: 'Export list' }).click()
  await expect(priya.getByRole('alert')).toContainText('Exports are blocked')
  await priya.goto(`${OFFICE}/#student/${strangers[0]}`)
  await expect(priya.getByText("This student isn't available to you.")).toBeVisible()
  await priya.screenshot({ path: `${SHOTS}/refused-student.png` })
  await priya.goto(`${OFFICE}/#student/${strangers[1]}`)
  await expect(priya.getByRole('alert').filter({ hasText: 'A manager must unlock it' })).toBeVisible()
  const incident = manager.getByRole('region', { name: 'Incidents' }).getByRole('listitem').first()
  await expect(incident).toContainText('70 points: 1 export attempt, 2 attempts on students of other counsellors')
  await expect(incident).toContainText('Session locked, needs review')
  await manager.screenshot({ path: `${SHOTS}/incident.png` })
  await incident.getByRole('button', { name: 'Review and unlock' }).click()
  await incident.getByLabel('What did you find?').fill('Priya followed two old links')
  await incident.getByRole('button', { name: 'Unlock' }).click()
  await expect(incident).toContainText('Reviewed')
  await priya.reload()
  await expect(priya.getByRole('button', { name: 'Sign out' })).toBeVisible()
})
