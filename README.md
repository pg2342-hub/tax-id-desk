# tax-id-desk

A billing setup that marks a business customer's VAT ID "Valid" because it has the right shape will apply reverse charge to it. If the buyer is not actually a VAT-registered business today, the seller owes the VAT it never charged. This desk takes tax IDs as customers typed them, cleans them up, checks each one live with the tax authority, keeps the authority's answer as proof, and works out what each invoice should say. Anything that would change the tax on invoices already sent goes to a review queue for a person.

**Demo:** https://pranavgudise.dev/tax-id-desk/

## What it ran on

Real IDs, not test numbers. German and Austrian companies must print their VAT ID in their Impressum, and Norwegian companies print their organisation number with MVA. The desk reads those pages for 116 technology companies (see `data/companies.csv`) in two lists:

- **Published today.** The live legal notice of each company.
- **Published around 2019.** The same pages as the Internet Archive saved them between 2018 and 2020. This stands in for a customer list whose IDs were collected at signup years ago, which is what a new customer hands over in week one.

Every ID from both lists is checked against the authority today: the EU's VIES service for Germany and Austria, and Norway's Brønnøysund register (VAT register flag, bankruptcy and winding-up flags, deleted entities).

## Results (December 8, 2026)

| | Published today | Published around 2019 |
|---|---|---|
| Companies | 92 | 53 of 116 (archive throttling stopped the rest) |
| Legal notice with an ID found | 56 | 4 |
| IDs read and agreed on by 3 reads | 55 | 4 |
| Right shape and check digit | 55 | 4 |
| Confirmed by the authority today | 55 | 4 |
| Tax would change on invoices already sent | 0 | 0 |
| Sent to a person | 0 | 2 |

What the numbers say:

- **Every ID a company publishes today is live.** A format check and the authority agree on all 55, so on this list nothing about the tax would change. The desk's value here is the proof it keeps (the VIES request time or the Brønnøysund record per ID), which a format check does not give you if a tax office asks later.
- **Old IDs drift even when they still validate.** Two of the four 2019 IDs (Forto, AUTO1 Group) are no longer the ID those companies publish. The old numbers still pass VIES, because they belong to entities that still exist, so a recheck alone would not catch it. The desk compares against the current page and sends those two to a person to confirm which entity the customer is billed as.
- **Germany returns no names.** VIES answers "valid" for German IDs without the registered name or address, so a name check is impossible there. 31 of 31 German checks came back without a name. Austria and Norway returned names, and all of them matched the name on the page.
- **Pages are the hard part, not the check.** 37 of 92 companies gave no usable ID: bot blocks (403/429), pages built in JavaScript, and links the crawler did not find. In a real onboarding the list comes from the customer's billing system, so this gap does not apply, but it is why a first week should start from the billing export.

## How it decides

For each ID:

1. **Clean.** Strip spaces, dots and labels; keep the country prefix (Austria keeps its `U`).
2. **Shape and check digit.** Germany ISO 7064 MOD 11,10; Austria's own formula; Norway MOD 11 with weights 3,2,7,6,5,4,3,2.
3. **Authority.** VIES for DE/AT, Brønnøysund for NO. Unavailable answers are retried, then marked Retry, never guessed.
4. **Decision.** Verified means reverse charge applies and the invoice carries the reverse-charge note (Article 196 for DE/AT, merverdiavgiftsloven § 11-3 for NO). Not confirmed means charge local VAT through EU non-Union OSS (19% DE, 20% AT) or VOEC (25% NO).
5. **Act or ask.** If the authority confirms and nothing about the tax changes, the desk sets the status itself. If the answer would flip the tax on invoices already sent, or the name or the current ID does not match, it goes to `results/review_queue.csv` with the reason and the invoice wording a reviewer would approve.

Claude (claude-opus-5-5, Message Batches API) reads each legal-notice snippet three times. A read counts only if all three agree and code confirms that the ID and the company name appear verbatim on the page. The model never decides tax status; the authority does.

Cost of both runs: $0.65 for today's list and $0.04 for the 2019 list.

## Run it yourself

Everything with network access runs in GitHub Actions (`.github/workflows/run.yml`).

- Full run: push a change to `.run/full`. The cohorts to collect and read are listed in `.run/cohorts` (`today` and/or an archive year such as `2019`).
- Recheck only (no model calls, just the live authority checks on stored IDs): push a change to `.run/recheck`.

Locally:

```
pip install -r requirements.txt
python -m tid.collect --cohort today
ANTHROPIC_API_KEY=... python -m tid.extract --cohort today --runs 3
python -m tid.verify --cohort today
python -m tid.decide
python scripts/build_demo.py
pytest
```

## A note on Sphere's docs

While reading the Sphere API docs for how tax ID status is handled, I noticed the Stripe-hosted Checkout example shows a tax amount of 900 on a $100 line at 6%. At 6% it should be 600 (amounts in cents), so either the rate or the amount in the sample is off.
