# What EduCRM does not do

## Security and privacy

- **It cannot stop a photo or screenshot of a screen.** Contacts are masked, but names and messages can be read.
- **A student can say their number aloud** in a call. Numbers written in words, or shown in a picture, also get past redaction.
- **Demo device certificates are files, so they can be copied.** A real office needs keys that stay in the device's security chip (TPM).
- **Outside channels see the contact they deliver to.** An email provider must know the address. WhatsApp, SMS and phone providers would too.
- **Call sound and picture pass through LiveKit Cloud.** They are encrypted on the way, but not end to end.
- **In `gemini` mode, redacted text goes to Google.** Names EduCRM does not know, such as a parent's, can slip through. Google may use free-tier text to improve its products; it does not use paid-tier text that way. `AI_MODE=rules` sends nothing.
- **Cloudflare carries the public page**, including contacts that visitors type into the form. The demo tunnel has no uptime promise, and its address changes on every start.
- **In the demo, both processes run under one Windows account**, which can read both sets of secrets. A real setup needs separate accounts or machines.
- **Someone who can edit both the database and the checkpoint file** can hide a change to the log.
- **Consent for under-18s is a tick on a form.** Nobody checks who the guardian is.
- **Visitor records get a deletion date, but nothing deletes them automatically.** `reset-demo.ps1` deletes them all at once.
- **This is not legal advice or certified compliance** with the DPDP Act.

## Features

- **WhatsApp, SMS and phone calls are simulated.** They use the same signed webhook route as a real provider would.
- **Gemini has been tested only with a stand-in.** Google refused our key, so the demo shows "Basic summary", made by simple rules on this PC.
- **Email was tested with a local test mailbox**, not a real one.
- **The brief is a help, not a record.** Rules miss meaning, and AI can misread. Each point links to the message it came from.
- **Message texts are English.** Language is used only to choose a counsellor.
- **There is no calendar, call recording, document search, or support for several colleges.**

## Scale

- **There has been no load test.** The demo has 150 students and one server process. Several processes would need a shared message bus for live updates.
- **It runs on one PC, with no backup or failover.**
- **Costs are estimates.** See [COST_MODEL.md](COST_MODEL.md).
