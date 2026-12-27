// Films the three-minute video. Not a test: video/make.py starts it, after it has spoken the script.
import { chromium, expect, test, type Browser, type Locator, type Page } from '@playwright/test'
import { execFileSync } from 'node:child_process'
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { desk, framesFromOther, OFFICE, phone, PUBLIC, resetDemo, signIn } from './desk'

test.skip(!process.env.VIDEO, 'Only video/make.py films.')

const WORK = '../.local/video'
type Shot = { scene: string; pages: string[]; from: number; to: number }
const now = () => Date.now() / 1000

/** Saves a sharp picture each time the page changes, and shows where the mouse is. */
async function film(page: Page, name: string, scale: number) {
  mkdirSync(`${WORK}/frames/${name}`, { recursive: true })
  const mouse = () => {
    const dot = document.createElement('div')
    dot.style.cssText = 'position:fixed;z-index:9999;left:-14px;top:-14px;width:28px;height:28px;border-radius:50%;background:#1c5a3f55;border:2px solid #1c5a3f;pointer-events:none;transform:translate(60vw,60vh);transition:transform .35s ease-out,background .1s'
    document.documentElement.append(dot)
    addEventListener('mousemove', (e) => (dot.style.transform = `translate(${e.clientX}px,${e.clientY}px)`), true)
    addEventListener('mousedown', () => (dot.style.background = '#1c5a3fcc'), true)
    addEventListener('mouseup', () => setTimeout(() => (dot.style.background = '#1c5a3f55'), 200), true)
  }
  await page.evaluate(mouse)
  page.on('load', () => void page.evaluate(mouse))
  const cdp = await page.context().newCDPSession(page)
  const { width, height } = page.viewportSize()!
  await cdp.send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: scale, mobile: width < 500 })
  cdp.on('Page.screencastFrame', ({ data, metadata, sessionId }) => {
    writeFileSync(`${WORK}/frames/${name}/${metadata.timestamp!.toFixed(4)}.jpg`, Buffer.from(data, 'base64'))
    void cdp.send('Page.screencastFrameAck', { sessionId }).catch(() => {})
  })
  await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: Math.round(width * scale), maxHeight: Math.round(height * scale) })
}

const card = (big: string, small: string) => {
  const font = readFileSync('../web/node_modules/@fontsource-variable/bricolage-grotesque/files/bricolage-grotesque-latin-wght-normal.woff2').toString('base64')
  return `<style>@font-face{font-family:B;src:url(data:font/woff2;base64,${font});font-weight:200 800}
    body{margin:0;height:100vh;background:#efeadf;color:#1d1c1a;font-family:B;display:grid;align-content:center;padding:0 110px;box-sizing:border-box}
    h1{font-size:92px;line-height:1.04;margin:0;font-weight:700;letter-spacing:-.02em;max-width:12em}p{font-size:27px;margin:34px 0 0;color:#5d594f;max-width:34em;line-height:1.45}</style><h1>${big}</h1><p>${small}</p>`
}

test('film the demo', async () => {
  test.setTimeout(600_000)
  resetDemo()
  const { ai, scenes } = JSON.parse(readFileSync(`${WORK}/plan.json`, 'utf8')) as { ai: boolean; scenes: Record<string, { seconds: number; said: { at: number }[] }> }
  const browse = (camera: string) =>
    chromium.launch({
      channel: 'msedge',
      args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--disable-gpu', `--use-file-for-fake-video-capture=${resolve(WORK, `${camera}.y4m`)}`],
    })
  const [office, pocket] = await Promise.all([browse('counsellor'), browse('student')])
  const other = (b: Browser) => b.newContext({ viewport: { width: 1366, height: 768 } }).then((c) => c.newPage())

  // Everybody is ready before the filming starts.
  const [manager, priya, arjun, student, start] = await Promise.all([
    signIn(office, 'manager-desk', 'meera'), signIn(office, 'front-desk-1', 'priya'), signIn(office, 'front-desk-1', 'arjun'), phone(pocket), other(office)])
  const others = await manager.evaluate(async () => {
    const reply = await fetch('/api/students/search', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }).then((r) => r.json())
    return reply.students.filter((s: { counsellor: string }) => s.counsellor && s.counsellor !== 'Priya Singh').slice(0, 2).map((s: { id: string }) => s.id)
  })
  const open = (page: Page, tab: string) => page.getByRole('navigation', { name: 'Main' }).getByRole('button', { name: tab }).click()
  await open(manager, 'Overview')
  await open(priya, 'Today')
  await open(arjun, 'Team')
  await student.goto(PUBLIC)
  await start.setContent(card('Protect the student. Rescue the admission.', "EduCRM, for the NOVA '26 AI Hackathon.<br>This is the real app, filmed as it runs. Every name and number is made up, and the voice is a computer voice."))
  await film(manager, 'manager', 1.5)
  await film(priya, 'priya', 1.5)
  await film(arjun, 'arjun', 1.5)
  await film(student, 'student', 2)
  await film(start, 'card', 1.5)
  await start.addStyleTag({ content: 'html > div { display: none }' }) // No mouse on the title.
  await student.waitForTimeout(500)

  // Filmed time, which stands still during cut().
  const shots: Shot[] = []
  let scene = '', pages: string[] = [], from = 0, filmed = 0
  const stop = () => {
    const to = now()
    if (to > from) shots.push({ scene, pages, from, to })
    filmed += to - from
  }
  const show = (...names: string[]) => { stop(); pages = names; from = now() }
  const cut = async (work: () => Promise<unknown>) => { stop(); await work(); from = now() }
  const wait = (page: Page, until: number) => page.waitForTimeout(Math.max(0, until - filmed - (now() - from)) * 1000)
  /** Waits for sentence n of this scene. */
  const say = (n: number) => wait(start, scenes[scene].said[n].at)
  async function play(name: string, names: string[], work: () => Promise<unknown>) {
    scene = name; pages = names; filmed = 0; from = now()
    await work()
    await wait(start, scenes[name].seconds)
    stop()
    console.log(`${name}: ${filmed.toFixed(1)} s filmed, ${scenes[name].seconds.toFixed(1)} s spoken`)
  }
  const click = async (what: Locator) => { await what.hover(); await what.page().waitForTimeout(450); await what.click() }
  const point = async (what: Locator) => { await what.scrollIntoViewIfNeeded(); await what.hover() }

  await play('title', ['card'], async () => {})

  await play('enquiry', ['priya', 'student'], async () => {
    await student.getByLabel('Your name').pressSequentially('Judge Verma', { delay: 35 })
    await student.getByLabel('Course').selectOption('B.Tech CSE')
    await student.getByLabel('What would you like to know?').pressSequentially('Is there a scholarship for sports?', { delay: 22 })
    await student.getByLabel('Phone number').pressSequentially('+91 00000 98431', { delay: 25 })
    await student.getByLabel('Language you prefer').selectOption('Hindi')
    await click(student.getByRole('button', { name: 'Send enquiry' }))
    const row = priya.getByRole('region', { name: 'Priority' }).getByRole('listitem').filter({ hasText: 'Judge Verma' })
    await expect(row).toContainText('speaks Hindi')
    await point(row)
  })

  await play('call', ['priya', 'student'], async () => {
    await click(priya.getByRole('button', { name: 'Judge Verma' }))
    await priya.getByLabel('Message by Web chat').pressSequentially('Yes, there is. Shall we talk now?', { delay: 25 })
    await click(priya.getByRole('button', { name: 'Send', exact: true }))
    await expect(student.getByText('Yes, there is. Shall we talk now?')).toBeVisible()
    await cut(async () => {
      await priya.getByRole('button', { name: 'Video call' }).click()
      await priya.getByRole('button', { name: 'Invite and join' }).click()
      await expect(student.getByRole('button', { name: 'Join call' })).toBeVisible()
    })
    await say(1)
    await click(student.getByRole('button', { name: 'Join call' }))
    await cut(async () => {
      for (const page of [student, priya]) await expect.poll(() => framesFromOther(page), { timeout: 60_000 }).toBeGreaterThan(30)
    })
    await say(2)
    await point(priya.getByRole('definition').filter({ hasText: '8431' }))
    expect(await priya.content()).not.toContain('98431')
  })
  await priya.getByRole('button', { name: 'End call' }).click()
  await expect(student.getByLabel('Your message')).toBeVisible()

  // A student who has used many channels, and who now says no to one.
  await open(priya, 'Students')
  await priya.getByRole('searchbox').first().fill('Pooja Yadav')
  await priya.getByRole('button', { name: 'Pooja Yadav' }).first().click()
  await priya.getByRole('list', { name: 'Timeline' }).waitFor()
  await play('channels', ['priya'], async () => {
    const lines = priya.getByRole('list', { name: 'Timeline' })
    for (const [channel, text] of [['whatsapp', 'Is the hostel included in the fee?'], ['sms', 'Please send me the last date to apply.']]) {
      await priya.waitForTimeout(1000)
      await priya.evaluate(async ([channel, text]) => {
        const student_id = location.hash.split('/')[1]
        await fetch('/api/simulator', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ student_id, channel, text }) })
      }, [channel, text])
      await expect(lines.getByText(text)).toBeVisible()
      await point(lines.getByText(text))
    }
    await say(1)
    await point(lines.getByText('Simulated').first())
    await say(2)
    await click(priya.getByRole('article').getByRole('complementary').getByRole('checkbox', { name: 'WhatsApp' }))
  })

  await priya.goto(OFFICE) // Closes the open student.
  await open(priya, 'Today')
  await play('recover', ['priya'], async () => {
    await point(priya.getByRole('region', { name: 'Priority' }).getByRole('listitem').first())
    await say(1)
    await click(priya.getByRole('button', { name: 'Recover now' }))
    const box = priya.getByLabel('Message by WhatsApp')
    await expect(box).toHaveValue(/^Hello Rahul/)
    const brief = priya.getByRole('region', { name: 'Brief' })
    await expect(brief.getByText(ai ? 'AI brief by Gemini' : 'Basic summary').first()).toBeVisible()
    await point(box)
    await say(2)
    await point(brief)
    await say(3)
    await box.fill('')
    await box.pressSequentially("Hello Rahul, I am sorry I missed our call. I'll call you tomorrow at 5.", { delay: 18 })
    await click(priya.getByRole('button', { name: 'Send', exact: true }))
    await expect(priya.getByText('Recovered today: 1')).toBeVisible()
    await say(4)
    await click(brief.getByRole('button', { name: /^Make a task for .*5:00 pm$/i }))
    await click(brief.getByRole('button', { name: 'Save task' }))
    await expect(brief.getByText(/Task: .*5:00 pm/i)).toBeVisible()
  })

  const stranger = await desk(office)
  await stranger.getByRole('heading', { name: "This device can't open EduCRM" }).waitFor()
  await film(stranger, 'stranger', 1.5)
  await open(priya, 'Students')
  const feed = manager.getByRole('region', { name: 'Refused attempts' })
  await play('refused', ['stranger'], async () => {
    await say(1)
    show('priya')
    await click(priya.getByRole('button', { name: 'Export list' }))
    await expect(priya.getByRole('alert')).toContainText('Exports are blocked')
    await say(2)
    show('manager')
    await point(feed.getByText('Exports are never allowed.').first())
    await say(3)
    show('priya')
    await priya.goto(`${OFFICE}/#student/${others[0]}`)
    await expect(priya.getByText("This student isn't available to you.")).toBeVisible()
    await priya.waitForTimeout(900)
    await priya.goto(`${OFFICE}/#student/${others[1]}`)
    await expect(priya.getByRole('alert').filter({ hasText: 'A manager must unlock it' })).toBeVisible()
    await priya.waitForTimeout(1300)
    show('manager')
    await point(manager.getByRole('region', { name: 'Incidents' }).getByRole('listitem').first())
  })

  await play('log', ['manager'], async () => {
    await click(manager.getByRole('button', { name: 'Verify log' }))
    await expect(manager.getByText('The log is intact.')).toBeVisible()
    const row = execFileSync('../.venv/Scripts/python.exe', ['-m', 'educrm.local', 'edit-log'], { cwd: '../backend' }).toString().match(/row (\d+)/)![1]
    await say(1)
    await click(manager.getByRole('button', { name: 'Verify log' }))
    await point(manager.getByText(`Row ${row} is broken.`))
  })

  await play('team', ['arjun'], () => point(arjun.getByRole('region', { name: 'Workload' }).getByRole('row').nth(1)))

  await open(manager, 'Architecture')
  await play('architecture', ['manager'], async () => {
    await say(1)
    await manager.getByRole('heading', { name: 'What leaves the office' }).evaluate((e) => e.scrollIntoView({ behavior: 'smooth' }))
  })

  await open(manager, 'Cost')
  await play('cost', ['manager'], async () => {
    await point(manager.getByRole('region', { name: 'Cost per seat' }).getByRole('heading').first())
    await say(1)
    await point(manager.getByRole('region', { name: 'Assumptions' }).getByRole('spinbutton').first())
  })

  await start.setContent(card('EduCRM', "The code, the security note, the cost sheet and the list of what is simulated are in the repository.<br>In this film, WhatsApp, SMS and phone calls are simulated. The web chat and the video call are real."))
  await play('end', ['card'], () => start.waitForTimeout(3500))

  writeFileSync(`${WORK}/shots.json`, JSON.stringify(shots))
  resetDemo() // The film damages the log on purpose.
  await Promise.all([office.close(), pocket.close()])
})
