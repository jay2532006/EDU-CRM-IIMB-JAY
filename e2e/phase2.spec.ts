import { expect, test, type Browser } from '@playwright/test'
import { signIn } from './desk'

const SHOTS = '../.local/shots'

/** A judge's phone on the public page. */
async function enquire(browser: Browser, name: string, phone: string, shot = false) {
  const page = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage()
  page.on('pageerror', (e) => expect(e).toBeUndefined())
  await page.goto('http://localhost:8080')
  await page.getByLabel('Your name').fill(name)
  await page.getByLabel('Course').selectOption('B.Tech CSE')
  await page.getByLabel('What would you like to know?').fill(`Is there a scholarship? My father is on ${phone}`)
  await page.getByLabel('Language you prefer').selectOption('Hindi')
  await page.getByRole('button', { name: 'Send enquiry' }).click()
  await expect(page.getByRole('alert')).toContainText('phone number or an email')
  await page.getByLabel('Phone number').fill(phone)
  await page.getByLabel('WhatsApp').check()
  await page.getByLabel('I am under 18').check()
  await page.getByLabel('My parent or guardian agrees').check()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  if (shot) await page.screenshot({ path: `${SHOTS}/enquiry.png`, fullPage: true })
  await page.getByRole('button', { name: 'Send enquiry' }).click()
  await expect(page.getByText('Your enquiry is with a counsellor')).toBeVisible()
  await page.context().close()
}

test('an enquiry from a phone reaches a counsellor live, siblings stay apart, and leads move', async ({ browser }) => {
  const run = Date.now().toString().slice(-5)
  const digits = String(99999 - Number(run)).padStart(5, '0') // Not the name's digits, so finding them on screen means a leak.
  const phone = `+91 00000 ${digits}`
  const [brother, sister] = [`Aman Test${run}`, `Asmi Test${run}`]

  const manager = await signIn(browser, 'manager-desk', 'meera')
  const priya = await signIn(browser, 'front-desk-1', 'priya')
  await expect(priya.getByRole('button', { name: 'Rahul Sharma' })).toBeVisible()

  // Priya touches nothing. The lead arrives, assigned, with the reason.
  await enquire(browser, brother, phone, true)
  await expect(priya.getByRole('status').filter({ hasText: `New enquiry: ${brother}` })).toBeVisible()
  await priya.getByRole('button', { name: brother }).click()
  const details = priya.getByRole('complementary', { name: 'Details' })
  await expect(details.getByText(/Priya: .*mainly handles B\.Tech CSE, speaks Hindi, signed in now/)).toBeVisible()
  await expect(details.getByText(`•••••• ${digits.slice(-4)}`)).toBeVisible()
  await expect(priya.getByText('Is there a scholarship? My father is on [contact hidden]')).toBeVisible()
  expect((await priya.content()).includes(digits), 'the full number is on the page').toBe(false)

  // The timeline shows a note without the number typed into it.
  await priya.getByRole('group', { name: 'Reply by' }).getByText('Note').click()
  await priya.getByLabel('Note for the team').fill(`Mother will call from ${phone}`)
  await priya.getByRole('button', { name: 'Save note' }).click()
  await expect(priya.getByText('Mother will call from [contact hidden]')).toBeVisible()

  // Same number, different name: two students, and a person decides.
  await enquire(browser, sister, phone)
  await manager.getByRole('button', { name: /Needs review/ }).click()
  const review = manager.getByRole('article', { name: sister })
  await expect(review.getByText('Different name, so possibly family')).toBeVisible()
  await expect(review.getByRole('button', { name: brother })).toBeVisible()
  await manager.screenshot({ path: `${SHOTS}/review.png` })
  await review.getByRole('button', { name: 'Different people' }).click()
  await expect(review).toHaveCount(0)

  // The board: drag, then the list on the card, then lost with a reason.
  await priya.getByRole('button', { name: 'Pipeline' }).click()
  const column = (name: string) => priya.getByRole('region', { name, exact: true })
  const card = priya.getByRole('listitem').filter({ hasText: brother })
  await card.dragTo(column('Contacted'))
  await expect(column('Contacted').getByRole('button', { name: brother })).toBeVisible()
  await priya.getByLabel(`Stage of ${brother}`).selectOption('Qualified')
  await expect(column('Qualified').getByRole('button', { name: brother })).toBeVisible()
  await priya.screenshot({ path: `${SHOTS}/pipeline.png` })
  await priya.getByLabel(`Stage of ${brother}`).selectOption('Lost')
  await priya.getByLabel('Why was this lead lost?').fill('Joined another college')
  await priya.getByRole('button', { name: 'Mark as lost' }).click()
  await expect(column('Lost').getByRole('button', { name: brother })).toBeVisible()
  await priya.getByRole('button', { name: brother }).click()
  await expect(priya.getByText('Moved from Qualified to Lost by Priya Singh. Joined another college')).toBeVisible()

  await priya.getByRole('button', { name: 'Rahul Sharma' }).click()
  await expect(priya.getByText('Call about the scholarship')).toBeVisible()
  await expect(priya.getByText('Simulated').first()).toBeVisible()
  await priya.screenshot({ path: `${SHOTS}/record.png` })
  await priya.setViewportSize({ width: 1920, height: 1080 })
  await priya.screenshot({ path: `${SHOTS}/record-1920.png` })
  await manager.getByRole('button', { name: 'Pipeline' }).click()
  await expect(manager.getByRole('button', { name: 'Show more' }).first()).toBeVisible()
  await manager.screenshot({ path: `${SHOTS}/pipeline-manager.png` })
})
