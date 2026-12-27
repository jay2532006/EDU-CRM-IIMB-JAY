import { expect, test, type Page } from '@playwright/test'
import { resetDemo, SHOTS, signIn } from './desk'

test.beforeAll(resetDemo)

/** Chooses a person in the open dialog and returns how many leads that person has now. */
const pick = async (page: Page, name: string) => {
  const option = page.getByRole('dialog').getByRole('option', { name })
  await page.getByRole('dialog').getByLabel('Counsellor').selectOption(await option.getAttribute('value'))
  return Number((await option.textContent())!.match(/, (\d+) of/)![1])
}

test('a team lead assigns and reassigns from one screen', async ({ browser }) => {
  const arjun = await signIn(browser, 'front-desk-1', 'arjun')
  await arjun.getByRole('button', { name: 'Team', exact: true }).click()
  const free = arjun.getByRole('region', { name: 'Nobody assigned' })
  await expect(free.getByRole('row')).toHaveCount(6)
  await free.getByRole('button', { name: 'Best match' }).first().click()
  await expect(arjun.getByRole('status').filter({ hasText: /is now with \w+ \w+\./ })).toBeVisible()
  await expect(free.getByRole('row')).toHaveCount(5)

  await free.getByRole('button', { name: 'Choose' }).first().click()
  const before = await pick(arjun, 'Sana Khan')
  await arjun.getByRole('dialog').getByLabel('Reason').fill('Sana met this family at the fair')
  await arjun.getByRole('dialog').getByRole('button', { name: 'Assign' }).click()
  await expect(free.getByRole('row')).toHaveCount(4)
  await expect(arjun.getByRole('region', { name: 'Workload' }).getByRole('row', { name: /Sana Khan/ })).toContainText(`${before + 1} of 25`)

  // The late promise moves to someone else, and Priya no longer has Rahul.
  await arjun.getByRole('region', { name: 'Late' }).getByRole('button', { name: 'Reassign' }).click()
  await expect(arjun.getByRole('dialog').getByRole('option', { name: /Priya Singh/ })).toHaveCount(0)
  await pick(arjun, 'Rohan Das')
  await arjun.getByRole('dialog').getByLabel('Reason').fill('Priya is on leave today')
  await arjun.screenshot({ path: `${SHOTS}/reassign.png` })
  await arjun.getByRole('dialog').getByRole('button', { name: 'Reassign' }).click()
  const work = arjun.getByRole('region', { name: 'Workload' })
  await expect(work.getByRole('row', { name: /Rohan Das/ })).toContainText('1 at risk')
  await expect(work.getByRole('row', { name: /Priya Singh/ })).toContainText('2 at risk')
})

test('a manager changes the cost and puts it back', async ({ browser }) => {
  const meera = await signIn(browser, 'manager-desk', 'meera')
  await meera.getByRole('button', { name: 'Cost' }).click()
  const total = meera.getByRole('region', { name: 'Cost per seat' }).getByRole('row', { name: /^Total/ })
  await expect(total).toHaveText('Total before GST₹437₹772₹1,012')
  await meera.getByLabel(/Add 18% GST/).check()
  await expect(total).toHaveText('Total with GST₹516₹911₹1,194')
  await meera.getByLabel(/Add 18% GST/).uncheck()
  await meera.getByLabel('SMS price').fill('1')
  await meera.getByLabel('SMS price').press('Enter')
  await expect(total).toHaveText('Total before GST₹517₹852₹1,092')
  await meera.getByLabel('Counsellor seats').fill('0')
  await meera.getByLabel('Counsellor seats').press('Enter')
  await expect(meera.getByRole('alert')).toContainText('Counsellor seats: enter a number from 1')
  await expect(meera.getByLabel('Counsellor seats')).toHaveValue('30')
  await meera.getByRole('button', { name: 'Restore defaults' }).click()
  await expect(total).toHaveText('Total before GST₹437₹772₹1,012')
})
