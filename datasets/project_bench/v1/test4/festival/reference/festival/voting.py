"""Award juries, ballots and tallies."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from festival.models import Guest

#: Points for the first, second and third place on a ballot.
POINTS = (3, 2, 1)


class BallotError(ValueError):
    """Raised for a ballot that cannot be accepted."""


@dataclass(frozen=True)
class Award:
    """A prize decided by its own jury among a list of nominated films.

    ``jury`` holds the guest ids of the jurors, ``nominees`` the film ids.
    """

    award_id: str
    name: str
    jury: frozenset[str]
    nominees: tuple[str, ...]


class Tally:
    """Collects the ballots for one award and works out the standings."""

    def __init__(self, award: Award) -> None:
        self.award = award
        self.ballots: dict[str, tuple[str, ...]] = {}
        self.closed = False

    def submit(self, juror: Guest, ranking: Sequence[str]) -> None:
        """Record a juror's ranking of up to three nominees, best first.

        Only members of this award's jury may vote. While voting is open a
        juror may vote again; the new ballot replaces the old one. Each film
        on the ballot must be a nominee and may appear only once.
        """
        if self.closed:
            raise BallotError(f"voting for {self.award.name} is closed")
        if juror.role != "jury":
            raise BallotError(f"{juror.name} does not sit on a jury")
        if juror.guest_id not in self.award.jury:
            raise BallotError(f"{juror.name} is not on the {self.award.name} jury")
        if not 1 <= len(ranking) <= len(POINTS):
            raise BallotError("a ballot ranks one to three films")
        if len(set(ranking)) != len(ranking):
            raise BallotError("a film appears twice on the ballot")
        unknown = [film for film in ranking if film not in self.award.nominees]
        if unknown:
            raise BallotError(f"not nominated: {', '.join(unknown)}")
        self.ballots[juror.guest_id] = tuple(ranking)

    def close(self) -> None:
        """Stop accepting ballots."""
        self.closed = True

    def has_quorum(self) -> bool:
        """True when at least two thirds of the jury have voted."""
        return 3 * len(self.ballots) >= 2 * len(self.award.jury)

    def scores(self) -> dict[str, int]:
        """Points per nominee: 3 for each first place, 2 for second, 1 for third."""
        totals = dict.fromkeys(self.award.nominees, 0)
        for ranking in self.ballots.values():
            for place, film in enumerate(ranking):
                totals[film] += POINTS[place]
        return totals

    def first_places(self) -> dict[str, int]:
        """How many ballots put each nominee first."""
        counts = dict.fromkeys(self.award.nominees, 0)
        for ranking in self.ballots.values():
            counts[ranking[0]] += 1
        return counts

    def standings(self) -> list[tuple[str, int]]:
        """Nominees with their points, winner first.

        More points rank higher. Films level on points are separated by the
        number of first places, then by film id.
        """
        scores = self.scores()
        firsts = self.first_places()
        order = sorted(scores, key=lambda film: (-scores[film], -firsts[film], film))
        return [(film, scores[film]) for film in order]

    def winner(self) -> str:
        """The winning film id; voting must be closed and have a quorum."""
        if not self.closed:
            raise BallotError("voting is still open")
        if not self.has_quorum():
            raise BallotError(f"{self.award.name} has no quorum")
        return self.standings()[0][0]
