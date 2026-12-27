import { expect, test, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { framesFromOther, phone, PUBLIC, SHOTS, signIn } from './desk'

test('a visitor chats and video calls, and every channel lands on one timeline', async ({ browser }) => {
  const run = Date.now().toString().slice(-5)
  const digits = String(99999 - Number(run)).padStart(5, '0')
  const name = `Kavya Test${run}`
  const priya = await signIn(browser, 'front-desk-1', 'priya')

  const visitor = await phone(browser)
  await visitor.goto(PUBLIC)
  await visitor.getByLabel('Your name').fill(name)
  await visitor.getByLabel('Course').selectOption('B.Tech CSE')
  await visitor.getByLabel('What would you like to know?').fill('Is there a hostel?')
  await visitor.getByLabel('Phone number').fill(`+91 00000 ${digits}`)
  await visitor.getByRole('textbox', { name: 'Email' }).fill(`kavya${run}@example.com`)
  await visitor.getByLabel('Language you prefer').selectOption('Hindi')
  await visitor.getByRole('checkbox', { name: 'WhatsApp' }).check()
  await visitor.getByRole('checkbox', { name: 'Email' }).check()
  await visitor.getByRole('button', { name: 'Send enquiry' }).click()
  await expect(visitor.getByText('Is there a hostel?')).toBeVisible()

  // Chat, both ways, with no reload on either side.
  await priya.getByRole('button', { name }).click()
  const timeline = priya.getByRole('list', { name: 'Timeline' })
  await priya.getByLabel('Message by Web chat').fill('Yes, two hostels on campus.')
  await priya.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(visitor.getByText('Yes, two hostels on campus.')).toBeVisible()
  await expect(visitor.getByText(/^Priya, /)).toBeVisible()
  await visitor.getByLabel('Your message').fill(`Great. Call my mother on +91 00000 ${digits}`)
  await visitor.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(timeline.getByText('Great. Call my mother on [contact hidden]')).toBeVisible()
  await visitor.reload()
  await expect(visitor.getByText('Yes, two hostels on campus.')).toBeVisible()
  await visitor.screenshot({ path: `${SHOTS}/chat.png` })

  // Video in the browser, both ways, through LiveKit Cloud.
  await priya.getByRole('button', { name: 'Video call' }).click()
  await priya.screenshot({ path: `${SHOTS}/invite.png` })
  await priya.getByRole('button', { name: 'Invite and join' }).click()
  await visitor.screenshot({ path: `${SHOTS}/chat-invite.png` })
  await visitor.getByRole('button', { name: 'Join call' }).click()
  const joined = Date.now()
  for (const page of [visitor, priya]) {
    await expect.poll(() => framesFromOther(page), { timeout: 90_000 }).toBeGreaterThan(30)
    await expect(page.getByText('Media via LiveKit Cloud')).toBeVisible()
  }
  console.log(`Two-way video after ${((Date.now() - joined) / 1000).toFixed(1)}s`)
  await expect(timeline.getByText('In the call')).toBeVisible()
  await priya.screenshot({ path: `${SHOTS}/call.png` })
  await visitor.screenshot({ path: `${SHOTS}/call-phone.png` })
  await priya.getByRole('button', { name: 'End call' }).click()
  await expect(timeline.getByText(/Video call, \d+ minutes?\./)).toBeVisible()
  await expect(visitor.getByLabel('Your message')).toBeVisible() // The room closed, so the visitor is back in the chat.
  await expect(visitor.getByRole('button', { name: 'Join call' })).toHaveCount(0)

  // The other channels, from the presenter's page.
  await priya.getByRole('button', { name: 'Simulator' }).click()
  await priya.getByLabel('Find a student').fill(name)
  await priya.getByRole('list', { name: 'Matching students' }).getByRole('button', { name }).click()
  for (const what of ['WhatsApp message', 'SMS', 'calls the office phone', 'email']) {
    const option = await priya.getByLabel('What happens').locator('option', { hasText: what }).getAttribute('value')
    await priya.getByLabel('What happens').selectOption(option)
    const sent = priya.waitForResponse('**/api/simulator')
    await priya.getByRole('button', { name: `Send as ${name}` }).click()
    expect((await sent).status()).toBe(200)
  }
  await expect(priya.getByRole('status').filter({ hasText: `New message from ${name}` })).toBeVisible()
  await priya.screenshot({ path: `${SHOTS}/simulator.png` })
  await priya.getByRole('status').getByRole('button', { name: 'Open' }).click()
  for (const text of ['Is the hostel included in the fee?', 'Please send me the last date to apply.', 'Missed call. No voicemail.', 'which documents I need for the scholarship?'])
    await expect(timeline.getByText(text)).toBeVisible()
  await expect(timeline.getByText('Simulated')).toHaveCount(3)
  await expect(timeline.getByText('Local test mailbox')).toHaveCount(1)

  // A simulated reply says so. An email to anyone but a test recipient is blocked and says so.
  await priya.getByRole('group', { name: 'Reply by' }).getByText('WhatsApp').click()
  await priya.getByLabel('Message by WhatsApp').fill('Yes, it is included.')
  await priya.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(timeline.getByText('Delivered')).toBeVisible()
  await priya.getByRole('group', { name: 'Reply by' }).getByText('Email').click()
  await priya.getByLabel('Message by Email').fill('Here is the list.')
  await priya.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(timeline.getByText('Blocked: not a test recipient')).toBeVisible()

  // Withdrawn consent stops the channel and says why.
  await priya.getByRole('complementary', { name: 'Details' }).getByRole('checkbox', { name: 'WhatsApp' }).click()
  await priya.getByRole('group', { name: 'Reply by' }).getByText('WhatsApp').click()
  await expect(priya.getByText('Kavya has not agreed to contact by WhatsApp')).toBeVisible()
  await priya.screenshot({ path: `${SHOTS}/channels.png` })
  await priya.setViewportSize({ width: 1920, height: 1080 })
  await priya.screenshot({ path: `${SHOTS}/channels-1920.png` })
  expect((await priya.content()).includes(digits), 'the full number is on the page').toBe(false)
})

// Links go out only by email, and only to test recipients. So this test gives the open call a link of its own.
const LINK = `import sys, psycopg
from educrm import core, local
with psycopg.connect(local.owner_url("educrm")) as db:
    db.execute("UPDATE crm.call_sessions SET link_hash = %s WHERE id = (SELECT id FROM crm.call_sessions WHERE ended_at IS NULL ORDER BY expires_at DESC LIMIT 1)", (core.token_hash(sys.argv[1]),))`

test('a voice call is joined by link, once, with no camera', async ({ browser }) => {
  const priya = await signIn(browser, 'front-desk-1', 'priya')
  const visitor = await phone(browser)
  await visitor.goto(PUBLIC)
  const name = `Voice Test${Date.now().toString().slice(-5)}`
  await visitor.getByLabel('Your name').fill(name)
  await visitor.getByLabel('Course').selectOption('B.Tech CSE')
  await visitor.getByLabel('What would you like to know?').fill('Please call me')
  await visitor.getByRole('textbox', { name: 'Email' }).fill(`${name.replace(' ', '')}@example.com`)
  await visitor.getByLabel('Language you prefer').selectOption('Hindi')
  await visitor.getByRole('checkbox', { name: 'Phone or voice call' }).check()
  await visitor.getByRole('button', { name: 'Send enquiry' }).click()
  await priya.getByRole('button', { name }).click()
  await priya.getByRole('button', { name: 'Voice call' }).click()
  await priya.getByRole('button', { name: 'Invite and join' }).click()
  await expect(visitor.getByText('invites you to a voice call')).toBeVisible()

  const secret = `e2e-${crypto.randomUUID()}`
  execFileSync('../.venv/Scripts/python.exe', ['-c', LINK, secret], { cwd: '../backend' })
  const [guest, late] = [await phone(browser), await phone(browser)]
  await guest.goto(`${PUBLIC}/call#${secret}`)
  expect(guest.url().includes('#')).toBe(false)
  await guest.getByRole('button', { name: 'Join call' }).click()
  await expect(guest.getByText('Counsellor')).toBeVisible({ timeout: 30_000 })
  await expect(priya.getByRole('region', { name: `Call with ${name}` }).getByText('Student')).toBeVisible({ timeout: 30_000 })
  await expect(guest.getByRole('button', { name: 'Camera' })).toHaveCount(0)
  expect(await guest.locator('video').count()).toBe(0)
  const hears = (page: Page) => page.evaluate(() => [...document.querySelectorAll('audio')].some((a) => a.srcObject && a.currentTime > 1))
  for (const page of [guest, priya]) await expect.poll(() => hears(page), { timeout: 30_000 }).toBe(true)
  await priya.screenshot({ path: `${SHOTS}/voice.png` })

  await late.goto(`${PUBLIC}/call#${secret}`)
  await late.getByRole('button', { name: 'Join call' }).click()
  await expect(late.getByRole('alert')).toContainText('already been used')
  await priya.getByRole('button', { name: 'End call' }).click()
  await expect(guest.getByRole('heading', { name: 'You left the call' })).toBeVisible()
})

test('the front desk adds a walk-in', async ({ browser }) => {
  const name = `Walk Test${Date.now().toString().slice(-5)}`
  const manager = await signIn(browser, 'manager-desk', 'meera')
  await manager.getByRole('button', { name: 'Add walk-in' }).click()
  const form = manager.getByRole('dialog')
  await form.getByLabel('Name').fill(name)
  await form.getByLabel('Course').selectOption('MBA')
  await form.getByLabel('Email').first().fill(`${name.replace(' ', '')}@example.com`)
  await form.getByLabel('What did they ask?').fill('Asked about fees at the desk')
  await form.getByRole('checkbox', { name: 'SMS' }).check()
  await manager.screenshot({ path: `${SHOTS}/walkin.png` })
  await form.getByRole('button', { name: 'Save walk-in' }).click()
  await expect(form.getByRole('status')).toContainText(`${name} is saved.`)
  await form.getByRole('button', { name: 'Close' }).first().click()
  await manager.getByRole('button', { name }).click()
  await expect(manager.getByText('Asked about fees at the desk')).toBeVisible()
})

test('a slow, older answer does not wipe a call invitation', async ({ browser }) => {
  const name = `Slow Test${Date.now().toString().slice(-5)}`
  const priya = await signIn(browser, 'front-desk-1', 'priya')
  const visitor = await phone(browser)
  await visitor.goto(PUBLIC)
  await visitor.getByLabel('Your name').fill(name)
  await visitor.getByLabel('Course').selectOption('B.Tech CSE')
  await visitor.getByLabel('What would you like to know?').fill('Please call me')
  await visitor.getByLabel('Phone number').fill(`+91 00000 ${Date.now().toString().slice(-5)}`)
  await visitor.getByLabel('Language you prefer').selectOption('Hindi')
  const ready = visitor.waitForEvent('websocket').then((s) => s.waitForEvent('framereceived'))
  await visitor.getByRole('button', { name: 'Send enquiry' }).click()
  await ready
  await priya.getByRole('button', { name }).click()
  await priya.getByLabel('Message by Web chat').fill('One moment.')

  // Hold back the answer to the next read, as a weak phone signal would. It was read before the invitation existed.
  let late = Promise.resolve()
  let held = false
  await visitor.route('**/api/public/chat', async (route) => {
    const answer = await route.fetch()
    if (!held && (await answer.text()).includes('One moment.')) {
      held = true
      late = visitor.getByRole('button', { name: 'Join call' }).waitFor().then(() => route.fulfill({ response: answer }))
      return
    }
    await route.fulfill({ response: answer })
  })
  await priya.getByRole('button', { name: 'Send', exact: true }).click()
  await expect.poll(() => held).toBe(true)
  await priya.getByRole('button', { name: 'Video call' }).click()
  await priya.getByRole('button', { name: 'Invite and join' }).click()
  await expect(visitor.getByRole('button', { name: 'Join call' })).toBeVisible()
  await late
  await visitor.waitForTimeout(1000)
  await expect(visitor.getByRole('button', { name: 'Join call' })).toBeVisible({ timeout: 1 })
  await priya.getByRole('button', { name: 'End call' }).click()
})
