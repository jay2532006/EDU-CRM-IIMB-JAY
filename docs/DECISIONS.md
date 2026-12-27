# Decisions

## Phase 0 (Dec 27, 2026)

- **Own PostgreSQL data folder on port 5433**, made with the installed PostgreSQL programs. It needs no admin rights or `postgres` password, and existing databases are untouched.
- **All generated files live in `.local/`**: database, secrets, certificates, logs, portable tools. One ignored folder, so nothing leaks into git.
- **The four `.ps1` scripts are thin.** The work is in `backend/educrm/local.py`, where it can be tested.
- **Secrets are split by process.** `api` can load only `api.env` and its own keys from `.env`; `broker` likewise. Both run under one Windows account in the demo, so this limits mistakes, not that account's owner.
- **The office CA carries name constraints** (localhost and private networks only), so trusting it cannot endanger other websites.
- **`OFFICE_CIDRS` is fixed at setup** to this PC's address. Following the current network would make any Wi-Fi "the office".
- **Nginx logs never contain query strings**, which can carry tokens.
- **Gemini calls use the Interactions API with `store: false`.** By default Google keeps each request for 1 day (free tier) or 55 days (paid tier).
- **Two separate web builds**, so the public listener never serves staff code.
- **Video tokens travel after `#` in the link**, so no server logs them. Since phase 3 these are single-use guest links.
- **The brief gives no submission deadline.** The plan finishes at 3:00 PM on Dec 28, three hours before the final.
- **`demo.ps1` waits for Cloudflare's own DNS** before showing the public address. A new tunnel address does not work for its first few seconds.
- **Static files are compressed and cacheable.** On a slow upload link the call script took about 20 seconds through the tunnel; compressed, it took about 2.4.
- **The video test runs Edge with `--disable-gpu`**, because headless Edge ends its own fake camera otherwise. The app itself is unaffected.

## Phase 1 (Dec 27, 2026)

- **Student search is a POST**, so a phone number typed into the search box never becomes part of a URL.
- **Missing, malformed and unassigned student IDs get the same reply.** A search that also matches hidden students is logged for managers only, because showing it to the person would reveal that the record exists.
- **Locking a session locks all of that person's open sessions and blocks a new sign-in**, or a second browser would get round it.
- **A sign-in is tied to the device it was made on.** A copied cookie fails on another device.
- **Managers cannot revoke the device they are using or lock themselves**, so a demo cannot lock everyone out.
- **Changes are logged before they are saved.** If the log cannot be written, the change does not happen.
- **Every audit row is also written to a checkpoint file outside the database.** An administrator who rebuilds the whole chain is still caught. Someone who can edit both the database and that file is not.
- **Error replies never repeat the input.** FastAPI's defaults would echo a mistyped phone number back.
- **Own phone number rule instead of a library**, because libraries reject the demo's impossible `+91 00000` range.
- **One generated demo password** in `.local/demo-logins.txt`, never in git.
- **Live connections are kept in memory**, which is right for one `api` process.

## Phase 2 (Dec 27, 2026)

- **A typed number or email never joins two records by itself.** Anyone can type somebody else's number. It creates a new lead and a "Needs review" item. Only a contact proved by its channel, such as the sender of a received email, joins its one student automatically.
- **The vault decides whose a contact is**, in the same transaction that stores it. The CRM only receives student IDs.
- **Arrivals are handled one at a time.** That is what lets two enquiries in the same second notice each other. It is plenty for an admissions office; per-contact locks would be the next step.
- **Joined records are hidden, not deleted**, so old audit rows still make sense.
- **"Availability" in the allocation score means signed in now.** Being on shift, having room and handling the course are filters. If nobody fits, the lead waits and says so.
- **Team leads also see leads nobody has yet**, because those belong to no team and someone has to pick them up.
- **A stage move names the stage the person saw**, so two people cannot overwrite each other. "Lost" needs a reason.
- **Lists show the newest lead first**, so an arriving enquiry slides in at the top.
- **The enquiry form always gives the same answer**, so it never tells a stranger that a number is already known. It accepts about ten enquiries a minute per visitor.
- **`delete_after` is stored for visitors but nothing acts on it yet.** `reset-demo.ps1` is what deletes their details, and the page says so.
- **Sample messages carry the "Simulated" tag** on WhatsApp, SMS and calls, and sample students carry "Sample record".
- **The pipeline board uses the browser's own drag and drop, plus a list on every card** for keyboards. No extra library. The board and timeline were written fresh, not adapted from Atomic CRM.
- **shadcn's `cn` package was not installed.** The copied components use our own three-line helper with the packages already approved.

## Phase 3 (Dec 27, 2026)

- **Consent rules.** Phone, WhatsApp, SMS and email need the student's agreement. Web chat and video are opened by the student, so they are allowed until withdrawn. Under-18s also need a guardian's agreement. This is a prototype flow, not verified parental consent.
- **The screen shows why a channel is blocked, and the server checks again on every send.** Both use the same function.
- **A call link works once, for 15 minutes.** Only its hash is stored. The secret sits after `#`, so no server logs it. Sending a new invitation cancels the old one.
- **Call invitations go by web chat or email only.** A simulated WhatsApp or SMS link would reach nobody.
- **No chat or screen sharing inside a call.** Text there would skip redaction and the timeline. LiveKit sees only "Counsellor", "Student" and random IDs.
- **Locking a person or revoking a device also ends their calls.**
- **A message is saved before it is sent**, so nothing leaves without a trace. If sending fails, it stays as "Not delivered".
- **Staff messages are redacted too**, so nobody can pass on a private number.
- **The visitor's chat shows only that chat.** The key to it is kept until the browser tab closes.
- **Live connections never carry message text.** They say "read again", and the page asks through the normal, checked route. A new message also names the student, only to staff who may open that record.
- **The simulator plays a provider.** The broker signs each event and sends it to the public webhook, so signature, age and duplicate checks really run.
- **A sender's address counts as proof only if the mail server confirmed it (`dmarc=pass`)** or it is the local test mailbox. Otherwise a person reviews the match.
- **With a real mailbox, only mail from `TEST_RECIPIENTS` is read**, so personal email is never imported.
- **Mailpit listens on this PC only and needs a password**, because it shows real addresses.
- **No real telephony provider is connected**, so no real person can be called or messaged by mistake.
- **The visitor page reads every few seconds if the live connection is blocked**, as some networks do.

## Phase 4 (Dec 27, 2026)

- **The recovery queue is worked out from the timeline each time**, not stored, so it cannot go stale. Only what happened counts. Nothing about who the student is goes into the score.
- **"About to be lost" means 30 points or more.** A question less than an hour old is listed but not counted, because a new enquiry is not a neglected one.
- **A lead is recovered when a message arrives or a call is joined.** A blocked or failed message recovers nobody. After contact, a deadline or an unfinished form stays quiet for 24 hours.
- **Drafts are fixed sentences filled from the record.** They state no fee, date or rule that is not there.
- **The brief says who wrote it.** "AI brief by Gemini" or "Basic summary". Opening a student never waits for Google: the basic summary shows first and Gemini's replaces it when ready.
- **An old brief is never shown for a new situation.** Any new event on the timeline makes it invalid.
- **Before text goes to Gemini**, contacts, record numbers, the student's name and every staff name are removed. A name EduCRM does not know, such as a parent's, can still slip through.
- **Every point must name the line it came from.** A point without a real source is dropped, and so is a "promise" from a line the student wrote.
- **If Gemini fails, it rests for a minute**, or ten minutes if Google refused the key, so a bad key is not tried on every click.
- **Code decides every date.** An hour without am or pm means 8 in the morning to 7 in the evening.
- **Risk rules count each export attempt.** Opening one record asks for several things at once, so requests for the same student within 10 seconds are one attempt.
- **Only going to another student counts as a view.** An open record refreshes itself.
- **A manager over the limit is reported, not locked.** With one manager, nobody could unlock them.
- **A review wipes the slate**, or the next click would lock the person again.
- **The address names the open student by record number**, so a colleague can be sent there. The server still decides who may look.
- **The `appointments` table was left out.** Nothing uses it, because a calendar is out of scope.

## Phase 5 (Dec 27, 2026)

- **"Live" means it answered.** EduCRM sends Gemini one made-up line at start and asks LiveKit Cloud for its room list at most every 25 seconds. A key that is only filled in is not shown as working.
- **The manager starts on Overview and the team lead on Team.** The manager has no Follow-ups tab: late tasks are on Team.
- **Team leads choose between "Best match" and a named person.** A reason is needed only for a named person, because the rules write their own.
- **Cost is worked out on the server**, so the page and the tests use one formula. Only changed numbers are stored, and only a manager sees or changes them.
- **Only call minutes differ between low, medium and high use.** Everything else has one editable number, which keeps the sheet short.
- **Two people in a call are two participant minutes**, as LiveKit counts them. When either free limit is passed, the whole Ship plan is charged.
- **The cost page does not hide GST.** It is off at first because prices are quoted without it, and the total says which one it is.
- **Assumptions with no source** (300 WhatsApp replies, 400 briefs, 1,500 and 400 tokens, 5 MB a minute, half the calls in the browser) are our guesses and are marked "Assumption".
- **The chat page ignores answers that arrive out of order.** On a slow phone, an older answer could land last and wipe a call invitation. It also reads again every 16 seconds, in case the live connection died quietly.
- **Red means blocked and nothing else**, so "End call" is dark, not red.
- **Cut:** a chart library. Bars are plain HTML with the number beside them.

## Phase 6 (Dec 27, 2026)

- **`educrm.local edit-log` changes a log row on purpose.** It writes to the database directly, as an administrator could, so the demo of Verify log is a real change and not a staged message.
- **A test compares the cost sheet with the formula**, so the document and the page cannot disagree.
- **Cost is quoted at medium use with half the calls by phone**, because that is the honest middle. The sheet also shows the cheaper settings.
- **The video is made by a script, from the real app.** The voice is a Windows voice and the call shows test pictures, and the video says so. Waiting for a call to connect is cut out.
- **The video and the PDFs are not in git.** They go to `submission/`, which is ignored.
- **`setup.ps1` and `demo.ps1` were tested in a fresh copy** of the repository, and the whole demo passed there.
