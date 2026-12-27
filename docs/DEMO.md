# Demo guide

Final: Microsoft Teams, Dec 28, 2026, 6:00 to 8:30 PM IST. Judges are remote and see your shared screen.

All commands run in PowerShell, in the project folder.

## Once, the day before

**1. Install the two device certificates.** This makes your Windows account trust the demo office. No admin rights are needed. Windows asks you to confirm the first one.

```powershell
Import-Certificate .local\certs\ca.crt -CertStoreLocation Cert:\CurrentUser\Root
```

```powershell
foreach ($d in 'front-desk-1','manager-desk') { Import-PfxCertificate ".local\certs\devices\$d.p12" -CertStoreLocation Cert:\CurrentUser\My -Password (ConvertTo-SecureString (Get-Content ".local\certs\devices\$d.password.txt") -AsPlainText -Force) }
```

**2. Restart Edge and Chrome**, then open `https://localhost:8443` in three windows. Each asks for a certificate.

| Window | Certificate | Sign in as |
|---|---|---|
| Edge | `EduCRM device: front-desk-1` | `priya`, counsellor |
| Chrome | `EduCRM device: manager-desk` | `meera`, manager |
| Chrome, Guest window | Press **Cancel** | Nobody. This is the **unregistered browser** |

The password is in `.local\demo-logins.txt`. If the Guest window still opens the sign-in page, close every Guest window and try again.

**3. Rehearse once with a real phone on mobile data.**

## 30 minutes before

1. Plug in the laptop, turn off sleep and notifications, and close everything you do not need.
2. Start fresh. The public address changes on every start, so do not restart after this.

```powershell
.\stop.ps1; .\demo.ps1; .\reset-demo.ps1
```

3. Open `.local\share.html` for the QR code. Scan it yourself and check that the page opens.
4. Sign in to both windows: `priya` on **Today**, `meera` on **Overview**.
5. Open the Guest window, but do not load the page yet.
6. In Teams, share your whole screen. Wear headphones, and turn your Teams camera off before the video call so the browser can use it.

## The first minute

| Time | Do | Say |
|---|---|---|
| 0–15 s | Show the QR code. A judge sends an enquiry. It slides into Priya's list | "Assigned to Priya in seconds, and it says why. Priya never sees the number." |
| 15–35 s | Open the lead, reply in the chat, press **Video call**, then **Invite and join**. The judge taps **Join call** | "One timeline, one click. The call runs in the browser, through LiveKit Cloud." |
| 35–60 s | Load the page in the Guest window. In Priya's window, open **Students** and press **Export list**. Show Meera's **Overview** | "An unregistered browser is refused. So is every export. The manager sees both, live." |

## If there is time

| Do | What it shows |
|---|---|
| Priya: **Today**, **Recover now**, and send a message with "I'll call you tomorrow at 5" | The lead leaves the list and "Recovered today" rises |
| Press **Make a task** in the brief | The promise becomes a follow-up at the right time |
| Meera: open someone else's student and copy the address. Paste it in Priya's window. Repeat with a second student | After the export, two attempts lock Priya's session |
| Meera: **Review and unlock**, with a reason | A person decides, not the score |
| Run the command below, then Meera presses **Verify log** | The changed row is named |
| Meera: **Cost** and **Architecture** | ₹ per seat, and what leaves the office |

This command changes a log row directly in the database, as a dishonest administrator could:

```powershell
cd backend; ..\.venv\Scripts\python.exe -m educrm.local edit-log; cd ..
```

Run `.\reset-demo.ps1` afterwards. It repairs the log, deletes what visitors typed, and signs everyone out.

## Say these plainly

- WhatsApp, SMS and phone calls are **simulated**.
- The brief says who wrote it: "Basic summary" or "AI brief by Gemini".
- All 150 students are made up.

## If something fails

| Problem | Do this |
|---|---|
| No judge scans the code | Use your own phone on mobile data |
| The public page does not open | Run `.\stop.ps1`, then `.\demo.ps1`. Show the new QR code. This takes about a minute, so talk through **Architecture** meanwhile |
| The laptop loses internet | Switch to a phone hotspot, then restart as above. The staff app keeps working on `localhost` without internet |
| No internet at all | Demo recovery, refusals, lock and Verify log. They need none. Use **Simulator** for incoming messages and the video for the rest |
| The video call does not connect | Press **Invite again**, or carry on in the chat |
| Gemini does not answer | Nothing to do. The basic summary appears by itself |
| Priya is locked by accident | Meera: **Review and unlock** |
| The certificate choice was wrong | Close every window of that browser and open it again |
| Anything else looks wrong | `.\reset-demo.ps1` takes about 10 seconds. Sign in again |

## Before every rehearsal

This runs the whole demo three times, in about three minutes, then restores the data:

```powershell
cd e2e; npx playwright test demo.spec.ts --workers=1 --repeat-each=3; cd ..
```
