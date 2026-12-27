# EduCRM security note

**Promise:** counsellors reach students on seven channels and never see a phone number or an email address. Student records open only on registered office devices, on the office network.

## How contacts stay hidden

- **Vault.** Contacts are encrypted with AES-256-GCM. Only one process, the broker, has the key. The CRM's own database account has no rights on the vault tables.
- **Masked only.** Staff screens receive `•••••• 4821`. The broker sends messages itself and never returns a contact.
- **Redaction.** Numbers and emails typed into messages, notes and forms become `[contact hidden]` before they are saved.
- **No export.** Every role is refused, and the attempt is logged.

## Who gets in

- **The gate checks every office request**, page files included: office network, valid device certificate, and a device a manager has approved. The CRM repeats the check, then checks the sign-in.
- **The public address** serves only the enquiry form, chat, guest calls and signed webhooks. Everything else is "not found".
- **Roles are checked on the server.** Counsellors reach their own students, team leads their team, managers all. A refusal does not reveal whether a student exists.
- **Risk rules** lock a session at 60 points: 30 per export attempt, 20 per try on someone else's student, 40 for more than 50 student views in 5 minutes. Only a manager can unlock, with a reason.

## What is recorded

Every view and every refusal is logged with person, device, student, reason and time. Each row carries a hash of the row before it, and a copy of the hashes is kept outside the database. **Verify log** names the first changed row.

## What leaves the office

| What | Goes to | Control |
|---|---|---|
| Call sound and picture | LiveKit Cloud | People are "Student" and "Counsellor". Guest links work once, for 15 minutes |
| Redacted text for the AI brief | Google Gemini | Known names, contacts and record numbers removed. `AI_MODE=rules` sends nothing |
| Public page traffic | Cloudflare tunnel | Includes what a visitor types. The staff app is never on the tunnel |
| Email | The mail provider, if one is set | It needs the address to deliver. The demo sends only to test recipients |

Google may use text sent on its free tier to improve its products, but not text sent on the paid tier. A real college should use the paid tier or `rules`.

## How it was tested

Automated tests try a missing, foreign and revoked certificate, a wrong network, forged headers, guessed student IDs and exports as every role. A leak scan plants known contacts, calls every route as each role, and searches replies, live messages, logs and CRM tables for them. All tests pass.

**Known gaps** are in [LIMITATIONS.md](LIMITATIONS.md): photos of a screen, spoken numbers, certificates that can be copied, and one Windows account running both processes in the demo. EduCRM supports good practice under the DPDP Act but is not certified as compliant.
