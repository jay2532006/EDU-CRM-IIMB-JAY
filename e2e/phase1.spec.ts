import { expect, test } from '@playwright/test'
import { desk, resetDemo, signIn } from './desk'

test.beforeAll(resetDemo)

test('masked contacts, blocked export, and refusals the manager sees live', async ({ browser }) => {
  const manager = await signIn(browser, 'manager-desk', 'meera')
  await manager.getByRole('button', { name: 'Overview' }).click()
  await expect(manager.getByText('Updates live')).toBeVisible()

  const priya = await signIn(browser, 'front-desk-1', 'priya')
  await priya.getByRole('button', { name: 'Rahul Sharma' }).click()
  await expect(priya.getByRole('definition').filter({ hasText: '4821' })).toHaveText('•••••• 4821')
  await priya.getByText('Add a contact').click()
  await priya.getByLabel('Number or address').fill('+91 00000 77331')
  await priya.getByRole('button', { name: 'Save to vault' }).click()
  await expect(priya.getByRole('definition').filter({ hasText: '7331' })).toHaveText('•••••• 7331')
  expect(await priya.content()).not.toContain('77331')

  await priya.getByRole('button', { name: 'Export list' }).click()
  await expect(priya.getByRole('alert')).toContainText('Exports are blocked for every role')
  await expect(manager.getByText('Exports are never allowed.').first()).toBeVisible()

  const stranger = await desk(browser)
  await expect(stranger.getByRole('heading', { name: "This device can't open EduCRM" })).toBeVisible()
  await expect(manager.getByText('unregistered browser').first()).toBeVisible()

  await manager.getByRole('button', { name: 'Verify log' }).click()
  await expect(manager.getByText('The log is intact.')).toBeVisible()
  await manager.screenshot({ path: '../.local/shots/manager.png' })
  await priya.screenshot({ path: '../.local/shots/counsellor.png' })

  // Locking signs Priya out on the spot, with no click on Priya's side.
  // Priya signed in after this list was opened, so finding Priya here also proves that it updates live.
  const staff = manager.locator('section', { has: manager.getByRole('heading', { name: 'Signed-in staff' }) })
  await staff.getByRole('row', { name: /Priya Singh/ }).first().getByRole('button', { name: 'Lock' }).click()
  await manager.getByLabel(/Reason to lock/).fill('Needs review')
  await manager.locator('form').getByRole('button', { name: 'Lock' }).click()
  await expect(priya.getByRole('alert')).toContainText('A manager must unlock it')
  await staff.getByRole('row', { name: /Priya Singh/ }).first().getByRole('button', { name: 'Unlock' }).click()
  await manager.getByLabel(/Reason to unlock/).fill('Checked with Priya')
  await manager.locator('form').getByRole('button', { name: 'Unlock' }).click()
  await expect(manager.getByText('Locked: Needs review')).toHaveCount(0)
})
