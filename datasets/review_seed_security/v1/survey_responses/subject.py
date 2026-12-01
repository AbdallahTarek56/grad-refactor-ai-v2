"""Survey responses: surveys with typed questions and anonymous answers, kept in sqlite.

Rules of the application:
- A survey has an owner, a title and up to MAX_QUESTIONS questions. A question is a dict
  {"id": str, "kind": "choice" | "scale" | "text", "options": [...]} ("options" only for
  choice). Scale answers are integers SCALE_MIN..SCALE_MAX.
- Respondents post their answers as a JSON object {question id: answer}. The payload is
  at most MAX_PAYLOAD_BYTES bytes and is parsed with json.loads only.
- Each accepted response gets a receipt code (secrets.token_urlsafe) the respondent can
  use to look at their own answers again; no names are stored.
- Only the survey owner may close a survey or read its results.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

MAX_QUESTIONS = 30
MAX_PAYLOAD_BYTES = 8 * 1024
MAX_TEXT_ANSWER = 500
RECEIPT_BYTES = 12
SCALE_MIN, SCALE_MAX = 1, 5
KINDS = ("choice", "scale", "text")


@dataclass
class Survey:
    id: int
    owner: str
    title: str
    questions: list[dict]
    closed: bool


def _parse_json(text: str, what: str) -> object:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError) as error:
        raise ValueError(f"{what} is not valid JSON") from error


def _check_question(question: dict) -> None:
    if not isinstance(question, dict) or not question.get("id"):
        raise ValueError("every question needs an id")
    if question.get("kind") not in KINDS:
        raise ValueError(f"question {question['id']!r} has an unknown kind")
    if question["kind"] == "choice" and len(question.get("options", [])) < 2:
        raise ValueError(f"question {question['id']!r} needs at least two options")


def _check_answer(question: dict, answer: object) -> None:
    kind = question["kind"]
    if kind == "choice" and answer not in question["options"]:
        raise ValueError(f"answer to {question['id']!r} is not one of the options")
    if kind == "scale" and (type(answer) is not int or not SCALE_MIN <= answer <= SCALE_MAX):
        raise ValueError(f"answer to {question['id']!r} must be {SCALE_MIN}..{SCALE_MAX}")
    if kind == "text" and (not isinstance(answer, str) or len(answer) > MAX_TEXT_ANSWER):
        raise ValueError(f"answer to {question['id']!r} must be text up to {MAX_TEXT_ANSWER} characters")


class SurveyStore:
    """Surveys and their responses in one sqlite database."""

    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.execute("CREATE TABLE surveys (id INTEGER PRIMARY KEY, owner TEXT, title TEXT, questions TEXT, closed INTEGER)")
        self.conn.execute("CREATE TABLE responses (receipt TEXT PRIMARY KEY, survey_id INTEGER, answers TEXT, received_at TEXT)")

    def create_survey(self, owner: str, title: str, questions: list[dict]) -> int:
        """Store a new open survey and return its id.

        Raises ValueError for an empty title, no questions, more than MAX_QUESTIONS,
        duplicate question ids or a malformed question.
        """
        if not title.strip():
            raise ValueError("title is required")
        if not 1 <= len(questions) <= MAX_QUESTIONS:
            raise ValueError(f"a survey has 1 to {MAX_QUESTIONS} questions")
        for question in questions:
            _check_question(question)
        if len({q["id"] for q in questions}) != len(questions):
            raise ValueError("question ids must be unique")
        cur = self.conn.execute(
            "INSERT INTO surveys (owner, title, questions, closed) VALUES (?, ?, ?, 0)", (owner, title, json.dumps(questions))
        )
        return cur.lastrowid

    def get(self, survey_id: int) -> Survey:
        """Return the survey with this id; KeyError when there is none."""
        row = self.conn.execute("SELECT id, owner, title, questions, closed FROM surveys WHERE id = ?", (survey_id,)).fetchone()
        if row is None:
            raise KeyError(survey_id)
        return Survey(row[0], row[1], row[2], _parse_json(row[3], "stored questions"), bool(row[4]))

    def _owned(self, survey_id: int, user: str) -> Survey:
        survey = self.get(survey_id)
        if survey.owner != user:
            raise PermissionError("only the survey owner can do this")
        return survey

    def submit(self, survey_id: int, payload: str, now: datetime) -> str:
        """Validate a JSON answers payload, store it and return the receipt code.

        Raises ValueError when the payload is larger than MAX_PAYLOAD_BYTES, is not
        a JSON object, names an unknown question, misses a question or holds an
        invalid answer, and also when the survey is closed. Unknown survey: KeyError.
        """
        if len(payload.encode("utf-8")) > MAX_PAYLOAD_BYTES:
            raise ValueError("payload is too large")
        survey = self.get(survey_id)
        if survey.closed:
            raise ValueError("survey is closed")
        answers = _parse_json(payload, "payload")
        if not isinstance(answers, dict):
            raise ValueError("payload must be a JSON object")
        by_id = {q["id"]: q for q in survey.questions}
        if set(answers) != set(by_id):
            raise ValueError("answers must cover exactly the survey questions")
        for question_id, answer in answers.items():
            _check_answer(by_id[question_id], answer)
        receipt = secrets.token_urlsafe(RECEIPT_BYTES)
        self.conn.execute(
            "INSERT INTO responses (receipt, survey_id, answers, received_at) VALUES (?, ?, ?, ?)",
            (receipt, survey_id, json.dumps(answers), now.isoformat()),
        )
        return receipt

    def my_answers(self, receipt: str) -> dict:
        """Return the answers stored under a receipt code; KeyError for an unknown code."""
        row = self.conn.execute("SELECT answers FROM responses WHERE receipt = ?", (receipt,)).fetchone()
        if row is None:
            raise KeyError("unknown receipt")
        return _parse_json(row[0], "stored answers")

    def close(self, survey_id: int, user: str) -> None:
        """Close the survey to new responses; only its owner may (PermissionError)."""
        survey = self._owned(survey_id, user)
        self.conn.execute("UPDATE surveys SET closed = 1 WHERE id = ?", (survey.id,))

    def response_count(self, survey_id: int) -> int:
        """Return how many responses the survey has (public, shown on the survey page)."""
        return self.conn.execute("SELECT COUNT(*) FROM responses WHERE survey_id = ?", (survey_id,)).fetchone()[0]

    def results(self, survey_id: int, user: str) -> dict[str, object]:
        """Return per-question results for the owner (PermissionError for anyone else).

        Choice questions give a {option: count} dict with every option, scale
        questions the average rounded to 2 places (None without answers), text
        questions the list of answers in arrival order.
        """
        survey = self._owned(survey_id, user)
        rows = self.conn.execute("SELECT answers FROM responses WHERE survey_id = ? ORDER BY received_at", (survey.id,)).fetchall()
        responses = [_parse_json(row[0], "stored answers") for row in rows]
        results: dict[str, object] = {}
        for question in survey.questions:
            values = [r[question["id"]] for r in responses]
            if question["kind"] == "choice":
                counts = Counter(values)
                results[question["id"]] = {option: counts[option] for option in question["options"]}
            elif question["kind"] == "scale":
                results[question["id"]] = round(sum(values) / len(values), 2) if values else None
            else:
                results[question["id"]] = values
        return results
