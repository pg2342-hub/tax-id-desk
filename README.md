# tax-id-desk

A billing setup that marks a customer's VAT ID "Valid" because it has the right number of digits will apply reverse charge to it, and if the buyer is not actually a VAT-registered business the seller owes the VAT it never charged. This desk reads a list of business buyers' tax IDs as they were typed, cleans them up, checks each one live with the tax authority, and works out which reverse-charge decisions would change and what each invoice should say. Changes to invoices already sent go to a review queue for a person.

**Demo:** https://pranavgudise.dev/tax-id-desk/

Results are filled in after the first live run.
