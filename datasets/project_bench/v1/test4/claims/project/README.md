# claims

Back-office tools for a small insurance claims office.

- `policies`: the policy book (cover periods, limits, deductibles, cancellations).
- `intake`: first notice of loss. A loss must be reported within the window of its line
  of business (home 30 days, motor 14, travel 60), counted in calendar days after the
  loss.
- `assessment`: fast track, referral to investigation, exclusions and the amount the
  insurer pays (deductible first, then the policy limit).
- `payouts`: payments on approved claims, in full or in instalments.
- `documents`: files uploaded by claimants, one folder per claim.
- `reports`: ageing, status counts, loss ratios and the payments export.

Amounts are `decimal.Decimal`. Run the tests with `python -m pytest`.
