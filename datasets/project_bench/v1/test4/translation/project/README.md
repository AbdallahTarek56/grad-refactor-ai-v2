# translation

Back office for a small translation agency.

- `clients`: clients with their payment terms, discount and VAT status.
- `db`: the client book in SQLite, with search and sorted listings.
- `documents`: incoming documents, word counts and repeated segments.
- `assignment`: translators, the language pairs they work in (source -> target)
  and choosing who gets a document.
- `deadlines`: business-day arithmetic and the delivery date promised to the client.
- `quotes`: per-word rates by pair, discounted repetitions, rush surcharge,
  client discount and the minimum fee.
- `invoices`: numbered invoices with VAT, due dates from the client's payment
  terms, payments and reminders.

Amounts are integer euro cents. Run the tests with `pytest`.
