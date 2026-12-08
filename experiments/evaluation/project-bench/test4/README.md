# test4: what the developer saw before the freeze

test4 (boatyard, catering, claims, coworking, festival, harvest, laundromat, translation) was
written by four authors who did not see the review code, the training data or the other
splits, and who did not report their seeded issues. The developer saw the validator's `ok`
lines and nothing of the manifests.

An automatic security review that runs on every commit in the developer's environment
reported three places in test4 before the freeze, which are probably seeded issues:

- `catering/project/catering/clients.py`: a SQL `LIKE` query built with an f-string;
- `laundromat/project/laundromat/maintenance.py`: an attachment path joined from a machine
  id and a file name without a containment check;
- `claims/project/claims/intake.py`: a mutable default argument (`notes: list[str] = []`).

No review code, prompt, setting or training data was changed because of these reports. The
review changes made the same day (coverage, the window cut, the architecture map, the
static detectors and the training data) were designed from the dev, test and test2 splits
before test4 existed.
