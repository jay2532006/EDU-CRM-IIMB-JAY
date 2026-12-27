import { expect, type Browser, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { readFileSync } from 'node:fs'

export const OFFICE = 'https://localhost:8443'
export const PUBLIC = readFileSync('../.local/public-url.txt', 'utf8').trim() // The tunnel, as a judge's phone would use it.
export const SHOTS = '../.local/shots'
const password = readFileSync('../.local/demo-logins.txt', 'utf8').split('\n')[0].trim().split(' ').pop()!

/** The same made-up data every time, with nobody signed in. */
export const resetDemo = () => void execFileSync('../.venv/Scripts/python.exe', ['-m', 'educrm.local', 'reset'], { cwd: '../backend' })

export async function desk(browser: Browser, certificate?: string) {
  const path = `../.local/certs/devices/${certificate}`
  const context = await browser.newContext({
    ignoreHTTPSErrors: true,
    viewport: { width: 1366, height: 768 },
    clientCertificates: certificate ? [{ origin: OFFICE, certPath: `${path}.crt`, keyPath: `${path}.key` }] : [],
  })
  const page = await context.newPage()
  page.on('pageerror', (e) => expect(e).toBeUndefined())
  await page.goto(OFFICE)
  return page
}

export async function signIn(browser: Browser, certificate: string, username: string) {
  const page = await desk(browser, certificate)
  await page.getByLabel('Username').fill(username)
  await page.getByLabel('Password').fill(password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await page.getByRole('button', { name: 'Students', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Students' })).toBeVisible()
  return page
}

export const phone = async (browser: Browser) => {
  const page = await (await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true })).newPage()
  page.on('pageerror', (e) => expect(e).toBeUndefined())
  return page
}

/** How many pictures from the other person this page has shown. */
export const framesFromOther = (page: Page) =>
  page.evaluate(() => {
    const tile = document.querySelector('[data-lk-local-participant="false"] video') as HTMLVideoElement | null
    return tile?.getVideoPlaybackQuality().totalVideoFrames ?? 0
  })
