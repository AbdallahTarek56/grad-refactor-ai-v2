# harvest

The farm office's tools for the season.

- `models`: fields, harvest loads, graded lots and market orders.
- `weights`: net weight from the shed scale (standard crates weigh 1.8 kg
  empty) and grain weight corrected to the standard moisture of the crop.
- `grading`: market classes extra, I and II by defect share and unit size,
  and the crates drawn for an inspection.
- `pricing`: the price list in SQLite. Money is handled as `Decimal` and
  rounded to the cent, halves up.
- `orders`: filling orders from the store, oldest lots first, and the invoice
  (5% off orders of 500 kg or more).
- `reports`: season and stock summaries.

Run the tests with `python -m pytest`.
