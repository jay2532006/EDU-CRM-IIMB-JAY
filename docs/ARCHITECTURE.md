# Architecture

![Diagram of EduCRM: the student's phone reaches only the public entrance, registered office browsers pass the office gate, and only the contact broker can open the vault](images/architecture.png)

The picture is the **Architecture** page of the running app. Its marks come from live checks. When it was taken, Google was refusing the Gemini key, so Gemini shows "Not answering".

```
Student's phone ─> Cloudflare tunnel ─> PUBLIC entrance ─> form, chat, guest calls, signed webhooks
                                                                    │
Office browser ──────────────────────> OFFICE entrance ─> gate ─────┤   Nginx, two listeners
                                       network + device certificate ▼
                                                        api: CRM server ──> crm tables (masked contacts)
                                                                    │ this computer only, shared secret
                                                                    ▼
                                                        broker ──> vault tables (encrypted contacts)
                                                                    │
                                                        email · WhatsApp, SMS, phone (simulated)

Both browsers ─> LiveKit Cloud: call sound and picture
api ──────────> Gemini: redacted text, only when AI_MODE=gemini
```

## The parts

| Part | What it does | Where |
|---|---|---|
| Public entrance | Serves the enquiry page and its few routes. Everything else is 404 | `edge/nginx.conf.template` |
| Office entrance and gate | Checks network and device certificate for every request, files included | `edge/`, `gate.py` |
| `api` | Roles, students, allocation, pipeline, recovery, briefs, risk rules, audit log | `backend/educrm/` |
| `broker` | Encrypts, matches and uses contacts. Never returns one | `broker.py`, `vault.py` |
| PostgreSQL | Two schemas and two accounts. The `api` account cannot read `vault` | `backend/migrations/` |
| Staff app and public page | Two separate builds, so the public side never serves staff code | `web/sites/` |

## One gateway for seven channels

Every channel is an adapter with the same four actions: send, start a session, read a webhook, report health. Everything that arrives goes through `intake.receive()`, which removes contacts from the text, matches the student, and adds one event to one timeline. Everything that is sent first passes `messages.why_not()`, which checks consent. A real WhatsApp or SMS provider would replace the simulator without changing the rest.

| Channel | Adapter | State |
|---|---|---|
| Web chat, walk-in | `webchat`, `walkin` | Live |
| Voice and video in the browser | `livekit` | Live, media via LiveKit Cloud |
| Email | `email` | Live. Uses a local test mailbox unless a real one is set |
| WhatsApp, SMS, phone calls | `simulator` | Simulated |

## Path to production (not built)

- **Chatwoot** as the inbox for real WhatsApp and SMS providers.
- **Phone calls over SIP** or click-to-call, so the number stays hidden on ordinary calls.
- **Document search**, so answers quote the college's own papers.
- **Hardware-backed device keys** that cannot be copied.

Reasons for the main choices are in [DECISIONS.md](DECISIONS.md).
