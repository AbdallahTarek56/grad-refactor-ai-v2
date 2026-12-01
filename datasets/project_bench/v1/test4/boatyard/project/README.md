# boatyard

Records for a small boatyard that hauls boats out in the autumn, keeps them on the
hard-standing over winter, repairs them and launches them again in spring.

- `models` - owners, boats and storage berths.
- `storage` - which boat is stored in which berth. A boat goes in the smallest free berth
  that is at least as long and as wide as the boat.
- `haulout` - bookings for the travel lift (Monday to Saturday, a fixed number of
  movements a day) and the spring launch plan.
- `repairs` - repair jobs with parts and labour. Labour is charged in started quarter
  hours at the yard's hourly rate.
- `invoicing` - invoices for repair work and winter storage, with VAT.
- `documents` - survey reports, insurance certificates and photos, one folder per boat.

Run the tests with `pytest`.
