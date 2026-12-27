import { expect, test, type Page } from '@playwright/test'
import { phone, PUBLIC, resetDemo, SHOTS, signIn } from './desk'

/** Names everything that sticks out of the window sideways. */
const tooWide = (page: Page) =>
  page.evaluate(() =>
    [...document.querySelectorAll('body *')]
      .filter((e) => !e.closest('.sr-only, svg') && e.getBoundingClientRect().right > innerWidth + 1 && getComputedStyle(e).position !== 'fixed')
      .map((e) => `${e.tagName} ${e.textContent?.slice(0, 40)}`),
  )

test.beforeAll(resetDemo)

for (const [username, certificate] of [['meera', 'manager-desk'], ['arjun', 'front-desk-1'], ['priya', 'front-desk-1']] as const)
  test(`every screen of ${username} fits`, async ({ browser }) => {
    const page = await signIn(browser, certificate, username)
    const tabs = await page.getByRole('navigation', { name: 'Main' }).getByRole('button').allTextContents()
    for (const [width, height] of [[1366, 768], [1920, 1080]]) {
      await page.setViewportSize({ width, height })
      for (const tab of tabs) {
        await page.getByRole('navigation', { name: 'Main' }).getByRole('button', { name: tab.replace(/ \(.*/, '') }).click()
        await expect(page.getByText(/^(Loading|Working out)/)).toHaveCount(0)
        await page.waitForTimeout(250)
        expect(await tooWide(page), `${tab} at ${width}`).toEqual([])
        await page.screenshot({ path: `${SHOTS}/look-${username}-${tab.replace(/ \(.*/, '')}-${width}.png` })
      }
    }
  })

test('the public page fits a phone', async ({ browser }) => {
  const page = await phone(browser)
  await page.goto(PUBLIC)
  await expect(page.getByRole('button', { name: 'Send enquiry' })).toBeVisible()
  expect(await tooWide(page)).toEqual([])
})
