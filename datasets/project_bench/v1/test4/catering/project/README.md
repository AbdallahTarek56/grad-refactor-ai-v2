# catering

Planning and pricing for an events catering company.

- `menus` - dishes, set menus, diets and allergens.
- `events` - booked events with guest counts and dietary needs, and the portions of each
  dish the kitchen has to prepare.
- `purchasing` - recipes scaled to the portions (plus a small kitchen overage) and the
  supplier order. Suppliers sell whole packs, and the order must cover what is needed.
- `staffing` - how many servers and chefs an event needs, shift lengths (evening shifts
  often end after midnight), seeded rotas and the weekly hours limit.
- `quotes` - client quotes: food per head with a minimum guest count and a large-event
  discount from 100 guests, staff time, service charge and deposit.
- `clients` - the client address book in SQLite.

Run the tests with `pytest`.
