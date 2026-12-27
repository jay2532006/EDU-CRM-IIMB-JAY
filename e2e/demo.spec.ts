// The live demo, in order: section 11 of the build prompt. Run it with --repeat-each=3 before every rehearsal.
import { expect, test } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { desk, framesFromOther, OFFICE, phone, PUBLIC, resetDemo, SHOTS, signIn } from './desk'

test.beforeEach(resetDemo)
test.afterAll(resetDemo) // The last step damages the log on purpose.

test('the whole demo', async ({ browser }) => {
  const manager = await signIn(browser, 'manager-desk', 'meera')
  await manager.getByRole('button', { name: 'Overview' }).click()
  const priya = await signIn(browser, 'front-desk-1', 'priya')
  await priya.getByRole('button', { name: 'Today', exact: true }).click()
  await expect(priya.getByRole('heading', { name: '3 admissions about to be lost' })).toBeVisible()

  await test.step('1. A judge sends an enquiry from a phone. It appears live, assigned, with the reason', async () => {
    const judge = await phone(browser)
    await judge.goto(PUBLIC)
    await judge.getByLabel('Your name').fill('Judge Verma')
    await judge.getByLabel('Course').selectOption('B.Tech CSE')
    await judge.getByLabel('What would you like to know?').fill('Is there a scholarship for sports?')
    await judge.getByLabel('Phone number').fill('+91 00000 98431')
    await judge.getByLabel('Language you prefer').selectOption('Hindi')
    await judge.getByRole('button', { name: 'Send enquiry' }).click()
    const row = priya.getByRole('region', { name: 'Priority' }).getByRole('listitem').filter({ hasText: 'Judge Verma' })
    await expect(row).toContainText('New. Priya: ')
    await expect(row).toContainText('speaks Hindi')
    await priya.screenshot({ path: `${SHOTS}/demo-1-arrived.png` })
    await expect(priya.getByRole('heading', { name: '3 admissions about to be lost' })).toBeVisible() // A new enquiry is not a neglected one.

    // 2. Chat, then a video call. The number stays masked throughout.
    await priya.getByRole('button', { name: 'Judge Verma' }).click()
    await expect(priya.getByRole('definition').filter({ hasText: '8431' })).toHaveText('•••••• 8431')
    await priya.getByLabel('Message by Web chat').fill('Yes, there is. Shall we talk now?')
    await priya.getByRole('button', { name: 'Send', exact: true }).click()
    await expect(judge.getByText('Yes, there is. Shall we talk now?')).toBeVisible()
    await priya.getByRole('button', { name: 'Video call' }).click()
    await priya.getByRole('button', { name: 'Invite and join' }).click()
    await judge.getByRole('button', { name: 'Join call' }).click()
    for (const page of [judge, priya]) {
      await expect.poll(() => framesFromOther(page), { timeout: 60_000 }).toBeGreaterThan(30)
      await expect(page.getByText('Media via LiveKit Cloud')).toBeVisible()
    }
    await priya.screenshot({ path: `${SHOTS}/demo-2-video.png` })
    expect(await priya.content()).not.toContain('98431')
    await priya.getByRole('button', { name: 'End call' }).click()
    await expect(judge.getByLabel('Your message')).toBeVisible()
  })

  const feed = manager.getByRole('region', { name: 'Refused attempts' })
  await test.step('3. An unregistered browser and an export are refused. Both appear live on the manager screen', async () => {
    const stranger = await desk(browser)
    await expect(stranger.getByRole('heading', { name: "This device can't open EduCRM" })).toBeVisible()
    await stranger.screenshot({ path: `${SHOTS}/demo-3-refused.png` })
    await expect(feed.getByText('unregistered browser').first()).toBeVisible()
    await priya.getByRole('button', { name: 'Students', exact: true }).click()
    await priya.getByRole('button', { name: 'Export list' }).click()
    await expect(priya.getByRole('alert')).toContainText('Exports are blocked')
    await expect(feed.getByText('Exports are never allowed.')).toBeVisible()
    await manager.screenshot({ path: `${SHOTS}/demo-3-manager.png` })
  })

  await test.step('4a. A lead is recovered, and the promise becomes a task', async () => {
    await priya.getByRole('button', { name: 'Today', exact: true }).click()
    await priya.getByRole('button', { name: 'Recover now' }).click()
    const box = priya.getByLabel('Message by WhatsApp')
    await expect(box).toHaveValue(/^Hello Rahul/)
    await box.fill("Hello Rahul, I am sorry I missed our call. I'll call you tomorrow at 5 about the scholarship.")
    await priya.getByRole('button', { name: 'Send', exact: true }).click()
    await expect(priya.getByRole('heading', { name: '2 admissions about to be lost' })).toBeVisible()
    await expect(priya.getByText('Recovered today: 1')).toBeVisible()
    const brief = priya.getByRole('region', { name: 'Brief' })
    await brief.getByRole('button', { name: /^Make a task for .*5:00 pm$/i }).click()
    await brief.getByRole('button', { name: 'Save task' }).click()
    await expect(brief.getByText(/Task: .*5:00 pm/i)).toBeVisible()
  })

  await test.step("4b. Two attempts on other people's students lock the session", async () => {
    const strangers = await manager.evaluate(async () => {
      const reply = await fetch('/api/students/search', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.json())
      return reply.students.filter((s: { counsellor: string }) => s.counsellor && s.counsellor !== 'Priya Singh').slice(0, 2).map((s: { id: string }) => s.id)
    })
    await priya.goto(`${OFFICE}/#student/${strangers[0]}`)
    await expect(priya.getByText("This student isn't available to you.")).toBeVisible()
    await priya.goto(`${OFFICE}/#student/${strangers[1]}`)
    await expect(priya.getByRole('alert').filter({ hasText: 'A manager must unlock it' })).toBeVisible()
    await expect(manager.getByRole('region', { name: 'Incidents' }).getByRole('listitem').first()).toContainText('Session locked, needs review')
    await manager.screenshot({ path: `${SHOTS}/demo-4-locked.png` })
  })

  await test.step('4c. A database admin edits the log, and Verify log names the row', async () => {
    await manager.getByRole('button', { name: 'Verify log' }).click()
    await expect(manager.getByText('The log is intact.')).toBeVisible()
    const row = execFileSync('../.venv/Scripts/python.exe', ['-m', 'educrm.local', 'edit-log'], { cwd: '../backend' }).toString().match(/row (\d+)/)![1]
    await manager.getByRole('button', { name: 'Verify log' }).click()
    await expect(manager.getByText(`Row ${row} is broken.`)).toBeVisible()
    await manager.screenshot({ path: `${SHOTS}/demo-4-broken.png` })
  })
})
