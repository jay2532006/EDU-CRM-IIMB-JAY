# EduCRM

A privacy-first admissions CRM. Counsellors talk to students on every channel without seeing a phone number or email.

![Today: three admissions about to be lost, worst first, with the reasons](docs/images/today.png)

- **Security:** office gate, encrypted contact vault, three roles, tamper-evident log, and risk rules that lock a session.
- **Students:** public enquiry form, duplicate matching, automatic allocation, pipeline, and seven channels on one timeline, with consent checked before every send.
- **Recovery:** a list of admissions about to be lost, a brief for every student, and promises that become tasks.
- **Overview:** a team lead screen, a live manager screen, a cost page and an architecture page.

| Document | What it answers |
|---|---|
| [Security note](docs/SECURITY.md) | How contacts are protected, and what is not covered. One page |
| [Cost per seat](docs/COST_MODEL.md) | ₹ per counsellor seat per month, with every price and assumption |
| [Architecture](docs/ARCHITECTURE.md) | The diagram, and the path of a message, a call and a refusal |
| [Limitations](docs/LIMITATIONS.md) | What is simulated, not built, or not proven |
| [Demo guide](docs/DEMO.md) | Setting up the windows, the script, and what to do if something fails |
| [Decisions](docs/DECISIONS.md), [third-party notices](docs/THIRD_PARTY_NOTICES.md) | Why it works this way, and what it is built on |

The made-up students come from [seed.py](backend/educrm/seed.py). It makes the same 150 students and their history every time.

## Real and simulated

| Part | Status |
|---|---|
| Enquiry form, matching, allocation, pipeline, timeline, notes | Real |
| Vault, device and network checks, roles, audit log | Real |
| The 150 students and their history | Made up, tagged "Sample record" |
| Web chat with a visitor, walk-in form, consent checks | Real |
| Voice and video calls in the browser | Real, media via LiveKit Cloud |
| Email | Real sending and receiving. Without a mailbox in `.env` it uses Mailpit on this PC, tagged "Local test mailbox". Anyone outside `TEST_RECIPIENTS` is blocked |
| Opportunity Recovery, follow-ups, risk rules with automatic lock | Real |
| Student brief | Real. "AI brief by Gemini" when Gemini answers, otherwise "Basic summary" from rules on this PC. The label always says which |
| Team, manager and architecture screens | Real. "Live" and "Working" come from a check of the running service |
| Cost page and cost sheet | An estimate. Each number is marked "Published rate" or "Assumption" |
| WhatsApp, SMS and phone calls | Simulated, tagged "Simulated". They use the same signed webhook route as a real provider, but no message or call leaves |

## Run it (Windows 11, no admin rights, no Docker)

You need Python 3.14, Node 24 and PostgreSQL 17 for Windows. EduCRM makes its own database folder and never touches your other databases.

```powershell
.\setup.ps1
```

Fill in `.env`, then:

```powershell
.\demo.ps1
```

`stop.ps1` stops everything it started. `reset-demo.ps1` restores the made-up data in about 10 seconds, deletes anything visitors typed and signs everyone out.

## Open the staff app

Import `.local\certs\devices\front-desk-1.p12` into the browser that acts as the office PC. Its password is in the `.password.txt` file beside it. Any browser without that certificate is refused.

Usernames and the generated demo password are in `.local\demo-logins.txt`. Try `priya` (counsellor), `arjun` (team lead) and `meera` (manager).

To add another device, run this, open the staff app with the new certificate once, then approve it as the manager:

```powershell
cd backend; ..\.venv\Scripts\python.exe -m educrm.local device front-desk-2
```

## Try the channels

1. Open the public page on a phone (`.local\share.html` has the QR code) and send an enquiry. The page turns into a chat.
2. In the staff app, open the new lead and reply. Then choose **Video call**. The phone shows **Join call**.
3. Open **Simulator** to send a WhatsApp, SMS, phone call or email as any student.
4. On the student's record, untick a channel under **May be contacted by**. Sending on it is refused, with the reason.

## Recover a lead

1. Sign in as `priya`. **Today** shows who is about to be lost, worst first, with the reasons.
2. Press **Recover now**. The worst case opens with a channel chosen and a draft to edit. Nothing is sent until you press **Send**.
3. Write a promise such as "I'll call you tomorrow at 5". The brief offers to make it a task at the right time.

## The team and the manager

![Overview: a locked session, refused attempts, devices, funnel and channels](docs/images/overview.png)

- **Team** (`arjun`) shows who has nobody, how busy each counsellor is, and what is late. **Best match** assigns a lead by the scoring rules; **Reassign** asks for a reason.
- **Overview** (`meera`) shows incidents, refused attempts, devices, staff, the funnel and the channels, all live. **Verify log** names the first row that was changed.
- **Cost** (`meera`) works out ₹ per counsellor seat per month for low, medium and high use. Change any assumption and the numbers follow.
- To see **Verify log** find a change, run `cd backend; ..\.venv\Scripts\python.exe -m educrm.local edit-log`. It edits the newest refused attempt behind the app's back.
- **Architecture** (everyone) shows what is live, simulated or only planned, and what leaves the office.

## What leaves this computer

- **Call audio and video** pass through LiveKit Cloud.
- **Redacted text** goes to Google Gemini when `AI_MODE=gemini`. With `AI_MODE=rules`, nothing is sent.
- **The public page** is reached through a Cloudflare tunnel.

## Tests

```powershell
cd backend; ..\.venv\Scripts\python.exe -m pytest
cd ..\e2e; npx playwright test --workers=1
```

Start `demo.ps1` first. The browser tests change the demo data, so run `reset-demo.ps1` afterwards. Most backend tests use a separate `educrm_test` database; the live ones sign in to the running demo. To run two parts of the backend suite at once, give each its own `TEST_DB_SUFFIX`, and run at most four parts, or PostgreSQL runs out of connections.

Before a rehearsal, run the whole demo three times. It takes about three minutes:

```powershell
cd e2e; npx playwright test demo.spec.ts --workers=1 --repeat-each=3
```

## The video

With `demo.ps1` running and [ffmpeg](https://ffmpeg.org) on the PATH, this films the real app, reads the script aloud with a Windows voice and writes the video and its subtitles to `submission/`. It takes about five minutes and resets the demo data.

```powershell
.\.venv\Scripts\python.exe video\make.py
```

The words are at the top of [video/make.py](video/make.py). The script checks Gemini first, so the video never says Gemini wrote a brief that the rules wrote.
