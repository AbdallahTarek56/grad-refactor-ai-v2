# laundromat

Back office for a chain of self-service laundromats.

- `machines`: washers and dryers per store, their state and fault counter.
- `pricing`: wash programs, the large-drum surcharge, dryer blocks and the
  morning off-peak discount.
- `cards`: prepaid customer cards, top-up bonuses, loyalty points and free cycles.
- `maintenance`: the maintenance log, technicians' photos and periodic services.
- `takings`: the day's sales, refunds, closing the day and the takings reports.

All amounts are integer euro cents. Run the tests with `pytest`.
