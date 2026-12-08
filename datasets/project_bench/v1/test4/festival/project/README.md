# festival

Office tools for a small film festival.

- `models`: films, venues, screenings and accredited guests.
- `schedule`: the screening schedule. A venue cannot host two screenings at
  once, and it needs its changeover time between them.
- `tickets`: seats held back on every screening for the jury (10%), the press
  (15%) and invited guests (20%), with a waiting list per screening.
- `voting`: each award has its own jury. A juror ranks up to three nominees
  (3, 2 and 1 points). A result counts only when two thirds of that jury have
  voted.
- `storage`: the programme as a JSON file.
- `reports`: press availability, award standings and jury booking gaps.

Run the tests with `python -m pytest`.
