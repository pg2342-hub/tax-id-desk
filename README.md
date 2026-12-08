# tax-id-desk

A billing setup that marks a business customer's VAT ID "Valid" because it has the right shape will apply reverse charge to it. If the buyer is not actually a VAT-registered business today, the seller owes the VAT it never charged. This desk takes business buyers' tax IDs, cleans them up, checks each one live with the tax authority, keeps the dated answer, and works out what each invoice should say. Anything that would change the tax on invoices already sent, or an ID that no longer matches the buyer, goes to a review queue for a person.

The setting is a hypothetical US software company selling a subscription to business customers in Germany, Austria and Norway, registered for EU non-Union OSS and Norway's VOEC for its consumer sales. The baseline it compares against assumes invoices so far were issued on a format-only check. None of the companies below is a customer of anyone here: they are real, public IDs used as test data.

**Demo:** https://pranavgudise.dev/tax-id-desk/

## What it ran on

Real IDs, not test numbers. German and Austrian companies must print their VAT ID in their Impressum, and Norwegian companies print their organisation number with MVA. The desk reads those pages for technology companies in `data/companies.csv` in two lists:

- **Published today.** The live legal notice of each of the first 92 companies.
- **Published around 2019.** The same pages, plus 24 companies that have merged, renamed or closed since, as the Internet Archive saved them between 2018 and 2020. This stands in for a customer list whose IDs were collected at signup years ago, which is what a new customer hands over in week one.

Every ID from both lists is checked against the authority today: the EU's VIES service for Germany and Austria, and Norway's Brønnøysund register (VAT register flag, bankruptcy and winding-up flags, deleted entities).

## Results (December 8, 2026)

| | Published today | Published around 2019 |
|---|---|---|
| Companies | 92 | 116 |
| Legal notice with an ID found | 55 | 36 |
| IDs read and agreed on by 3 reads | 55 | 36 |
| Right shape and check digit | 55 | 36 |
| Confirmed by the authority today | 55 | 32 |
| Tax would change on invoices already sent | 0 | 2 |
| Sent to a person | 0 | 8 |

What the numbers say:

- **Fresh IDs are fine; old ones are not.** All 55 IDs read from today's pages are live, so a format check and the authority agree on every one. Of the 36 IDs recovered from 2019 copies of the same pages, a format check still marks all 36 valid, but the authority confirms only 32.
- **Two would change the tax.** VIES no longer recognises two Austrian IDs: the one Bitpanda printed in 2018, when its legal entity was still Coinimal GmbH, and the one on Tricentis's 2018 legal notice. A setup that trusts the stored ID would keep applying reverse charge to both. The desk sends them to a person with the 20% Austrian VAT that invoices already sent left out.
- **Two Norwegian numbers left the VAT register but are still businesses.** DNB's 2018 page printed DNB ASA, the holding company, which is not VAT-registered; the bank today publishes DNB Bank ASA. Sbanken ASA, since merged into DNB, is also outside the VAT register. Neither means charging VOEC VAT, because both are still businesses, so the desk asks a person to confirm which entity is billed.
- **Some old IDs still pass but are no longer the one in use.** Forto and AUTO1 Group publish a different ID today than in 2019, and the 2019 Kapsch page printed the parent company's ID rather than Kapsch TrafficCom's, yet VIES still says the old ones are valid, so a recheck alone passes them. Hokify's 2018 ID is valid but registered to hokify GmbH, while the page then named JobSwipr GmbH, its earlier name. Wirecard's ID still validates, more than six years after its insolvency. All of these go to a person except Wirecard, where the authority still answers valid and nothing on file changed, which is a case only a human with the news would catch.
- **Germany returns no names.** VIES answers "valid" for German IDs without the registered name, so a name check is impossible there: 48 of 48 German answers across both lists had no name. Austria and Norway returned names, which is how the Hokify rename surfaced.
- **What the desk adds even when nothing changes** is a dated authority answer per ID. VIES only issues a consultation number when the seller's own VAT ID is sent with the request, which this public demo does not do; a real deployment would send it to get proof that holds up with a tax office.
- **Pages are the hard part, not the check.** 37 of 92 companies gave no usable ID today (bot blocks, pages built in JavaScript, links the crawler did not find), and the Internet Archive throttled many 2019 requests. In a real onboarding the list comes from the customer's billing system, so this gap does not apply.

## How it decides

For each ID:

1. **Clean.** Strip spaces, dots and labels; keep the country prefix (Austria keeps its `U`).
2. **Shape and check digit.** Germany ISO 7064 MOD 11,10; Austria's own formula; Norway MOD 11 with weights 3,2,7,6,5,4,3,2.
3. **Authority.** VIES for DE/AT, Brønnøysund for NO. Unavailable answers are retried, then marked Retry, never guessed.
4. **Decision.** Verified means reverse charge applies and the invoice carries the reverse-charge note (Article 196 for DE/AT, merverdiavgiftsloven § 11-3 for NO). An EU ID VIES does not recognise, or a Norwegian number that is not in the business register or has been deleted, means the buyer is treated as a consumer: charge local VAT through EU non-Union OSS (19% DE, 20% AT) or VOEC (25% NO). A Norwegian business that is outside the VAT register, being wound up, or a sub-unit is still a business, so VOEC does not apply; those go to a person (bill the parent for a sub-unit).
5. **Act or ask.** If the authority confirms and nothing about the tax changes, the desk sets the status itself. If the answer would flip the tax on invoices already sent, the name or the current ID does not match, or a Norwegian entity needs confirming, it goes to `results/review_queue.csv` with the reason and the invoice wording a reviewer would approve.

Claude (claude-opus-5-5, Message Batches API) reads each legal-notice snippet three times. A read counts only if all three agree and code confirms that the ID and the company name appear verbatim on the page. The model never decides tax status; the authority does.

Cost of the model reads: $0.65 for today's list and $0.37 for the 2019 list.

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

While reading the Sphere docs for how tax ID status is handled, I noticed that in the Stripe-hosted Checkout guide, Step 1's sample response shows a tax amount of 900 on a taxable amount of 10000 at a percentage of 6.0 (South Carolina), while Step 2 creates a Stripe tax rate of 9.0 for the same sale. 900 on 10000 is 9%, so the 6.0 looks like the state rate alone, with local tax left out of the percentage.
