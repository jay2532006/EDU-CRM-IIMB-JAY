# Cost per counsellor seat

**₹772 per counsellor seat per month** at medium use, before GST (₹911 with 18% GST). This is for a college with 30 counsellors, using real providers.

| ₹ per seat per month | Low use | Medium use | High use |
|---|---:|---:|---:|
| Call minutes per seat | 150 | 600 | 1,200 |
| Fixed cost | 238 | 238 | 238 |
| Phone calls | 60 | 240 | 480 |
| Browser calls | 0 | 155 | 155 |
| SMS | 20 | 20 | 20 |
| WhatsApp | 65 | 65 | 65 |
| AI briefs | 54 | 54 | 54 |
| **Total before GST** | **437** | **772** | **1,012** |
| **Total with 18% GST** | **516** | **911** | **1,194** |

Lines are rounded, so a column can differ from its total by ₹1.

## How to pay less

| Choice, at medium use | Before GST | With GST |
|---|---:|---:|
| Half the calls in the browser (the figure above) | 772 | 911 |
| All calls by phone | 857 | 1,012 |
| All calls in the browser | 532 | 628 |
| All calls in the browser, briefs by rules instead of Gemini | 478 | 564 |

- **Browser calls save up to ₹325 a seat** at medium use. They are also the calls EduCRM runs live today; phone calls are simulated.
- **At low use the mix is cheapest.** Half the calls fit LiveKit's free plan. All of them need the paid plan, which makes ₹532 a seat instead of ₹437.
- **More seats share the fixed cost.** With 100 seats, medium use costs ₹504 a seat.

## Prices from the providers

Read from the providers' own pages on Dec 27, 2026.

| Item | Published rate |
|---|---|
| WhatsApp update | ₹0.115 each |
| WhatsApp marketing | ₹0.8631 each |
| WhatsApp reply | First 1,000 per number each month free, then ₹0.115 |
| Gemini 3.5 Flash-Lite, paid tier | $0.30 per million tokens sent, $2.50 per million returned |
| LiveKit Cloud, free plan | 5,000 participant minutes and 50 GB a month |
| LiveKit Cloud, Ship plan | $50 a month with 150,000 minutes and 250 GB, then $0.0005 a minute and $0.12 per GB |

## Our assumptions

These are estimates, not quotes. Every one can be changed on the **Cost** page in the app.

| Item | Value |
|---|---|
| Counsellor seats | 30 |
| Fixed cost, such as the server and phone numbers | ₹7,150 a month for everyone |
| Phone call | ₹0.80 a minute |
| Calls made in the browser | 50% of minutes |
| Data in a browser call, mostly voice | 5 MB a minute per person |
| SMS | 100 a seat, ₹0.20 each |
| WhatsApp | 150 updates, 20 marketing messages and 300 replies a seat, on 1 number |
| AI briefs | 400 a seat, 1,500 tokens sent and 400 returned each |
| One US dollar | ₹92.89 |

## How it is worked out

- **Fixed:** 7,150 ÷ 30 = ₹238.
- **Phone, medium:** 300 minutes × ₹0.80 = ₹240.
- **Browser, medium:** 300 minutes × 30 seats × 2 people = 18,000 participant minutes. That is over the free plan, so $50 × 92.89 ÷ 30 = ₹155.
- **WhatsApp:** 150 × 0.115 + 20 × 0.8631 + (9,000 − 1,000) ÷ 30 × 0.115 = ₹65.
- **AI:** 400 × (1,500 × $0.30 + 400 × $2.50) ÷ 1,000,000 × 92.89 = ₹54.

**Not included:** staff pay, office computers, internet, setup work and support. The demo itself costs nothing: it uses free plans and a simulator.

The formula is in [`backend/educrm/cost.py`](../backend/educrm/cost.py), and a test checks this page against it.
