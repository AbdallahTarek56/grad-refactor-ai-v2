"""Saving and loading the festival programme as JSON files."""

from __future__ import annotations

import json
import logging
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from festival.models import Film, Screening, Venue
from festival.schedule import Schedule

log = logging.getLogger(__name__)


def programme_to_dict(programme: Schedule) -> dict[str, Any]:
    """Plain data for every film, venue and screening in the schedule."""
    films: dict[str, dict[str, Any]] = {}
    venues: dict[str, dict[str, Any]] = {}
    screenings = []
    for screening in programme:
        films[screening.film.film_id] = asdict(screening.film)
        venues[screening.venue.venue_id] = asdict(screening.venue)
        screenings.append(
            {
                "screening_id": screening.screening_id,
                "film_id": screening.film.film_id,
                "venue_id": screening.venue.venue_id,
                "start": screening.start.isoformat(),
            }
        )
    return {
        "films": list(films.values()),
        "venues": list(venues.values()),
        "screenings": screenings,
    }


def programme_from_dict(data: dict[str, Any]) -> Schedule:
    """Rebuild a schedule from the data written by programme_to_dict."""
    films = {row["film_id"]: Film(**row) for row in data["films"]}
    venues = {row["venue_id"]: Venue(**row) for row in data["venues"]}
    programme = Schedule()
    for row in data["screenings"]:
        programme.add(
            Screening(
                screening_id=row["screening_id"],
                film=films[row["film_id"]],
                venue=venues[row["venue_id"]],
                start=datetime.fromisoformat(row["start"]),
            )
        )
    return programme


def save_programme(path: Path, programme: Schedule) -> None:
    """Write the programme to a JSON file, replacing any earlier copy."""
    text = json.dumps(programme_to_dict(programme), indent=2, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def load_programme(path: Path) -> Schedule:
    """Read a programme saved by save_programme.

    Any failure is logged together with the file name and then raised to the
    caller unchanged.
    """
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return programme_from_dict(data)
    except Exception:
        log.exception("could not load the programme from %s", path)
        raise
