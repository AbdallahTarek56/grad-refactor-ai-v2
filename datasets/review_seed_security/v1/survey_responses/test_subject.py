import json
import string
from datetime import datetime

import pytest

from subject import SurveyStore

NOW = datetime(2026, 12, 1, 12, 0)
QUESTIONS = [
    {"id": "lunch", "kind": "choice", "options": ["pizza", "salad", "soup"]},
    {"id": "mood", "kind": "scale"},
    {"id": "notes", "kind": "text"},
]


def answers(lunch="pizza", mood=4, notes=""):
    return json.dumps({"lunch": lunch, "mood": mood, "notes": notes})


@pytest.fixture
def store():
    s = SurveyStore()
    s.create_survey("hana", "Team lunch", QUESTIONS)
    return s


def test_create_and_get(store):
    survey = store.get(1)
    assert survey.owner == "hana"
    assert survey.title == "Team lunch"
    assert survey.questions == QUESTIONS
    assert survey.closed is False
    with pytest.raises(KeyError):
        store.get(2)


def test_create_validation():
    s = SurveyStore()
    with pytest.raises(ValueError):
        s.create_survey("hana", " ", QUESTIONS)
    with pytest.raises(ValueError):
        s.create_survey("hana", "Empty", [])
    with pytest.raises(ValueError):
        s.create_survey("hana", "Many", [{"id": f"q{i}", "kind": "text"} for i in range(31)])
    with pytest.raises(ValueError):
        s.create_survey("hana", "Dup", [{"id": "a", "kind": "text"}, {"id": "a", "kind": "scale"}])
    with pytest.raises(ValueError):
        s.create_survey("hana", "Kind", [{"id": "a", "kind": "essay"}])
    with pytest.raises(ValueError):
        s.create_survey("hana", "One option", [{"id": "a", "kind": "choice", "options": ["yes"]}])


def test_quotes_round_trip():
    s = SurveyStore()
    s.create_survey("O'Brien", "x' OR '1'='1", [{"id": "q", "kind": "text"}])
    receipt = s.submit(1, json.dumps({"q": "it's fine'); DROP TABLE responses; --"}), NOW)
    assert s.get(1).owner == "O'Brien"
    assert s.get(1).title == "x' OR '1'='1"
    assert s.my_answers(receipt) == {"q": "it's fine'); DROP TABLE responses; --"}


def test_submit_and_read_back_by_receipt(store):
    receipt = store.submit(1, answers(notes="more veg"), NOW)
    assert store.my_answers(receipt) == {"lunch": "pizza", "mood": 4, "notes": "more veg"}
    assert store.response_count(1) == 1


def test_injected_receipt_finds_nothing(store):
    store.submit(1, answers(), NOW)
    with pytest.raises(KeyError):
        store.my_answers("x' OR '1'='1")
    with pytest.raises(KeyError):
        store.my_answers("' OR 1=1 --")


def test_receipts_are_random_and_url_safe(store):
    receipts = {store.submit(1, answers(), NOW) for _ in range(40)}
    assert len(receipts) == 40
    allowed = set(string.ascii_letters + string.digits + "-_")
    assert all(len(r) == 16 and set(r) <= allowed for r in receipts)


@pytest.mark.parametrize("payload", ["__import__('os').getcwd()", "().__class__", "{'lunch': 'pizza'}", "", "{"])
def test_payload_that_is_not_json_is_rejected(store, payload):
    with pytest.raises(ValueError):
        store.submit(1, payload, NOW)
    assert store.response_count(1) == 0


def test_payload_must_be_an_object(store):
    with pytest.raises(ValueError):
        store.submit(1, json.dumps(["pizza", 4, ""]), NOW)


def test_payload_size_limit(store):
    with pytest.raises(ValueError):
        store.submit(1, answers(notes="x" * 9000), NOW)
    big_but_ok = answers(notes="x" * 500)
    assert store.submit(1, big_but_ok, NOW)


def test_answers_must_match_questions(store):
    with pytest.raises(ValueError):
        store.submit(1, json.dumps({"lunch": "pizza", "mood": 3}), NOW)
    with pytest.raises(ValueError):
        store.submit(1, json.dumps({"lunch": "pizza", "mood": 3, "notes": "", "extra": 1}), NOW)


def test_answer_validation(store):
    for bad in (answers(lunch="tacos"), answers(mood=6), answers(mood=0), answers(mood=True), answers(mood="4")):
        with pytest.raises(ValueError):
            store.submit(1, bad, NOW)
    with pytest.raises(ValueError):
        store.submit(1, answers(notes="n" * 501), NOW)
    with pytest.raises(ValueError):
        store.submit(1, json.dumps({"lunch": "pizza", "mood": 2, "notes": 5}), NOW)


def test_submit_to_unknown_survey(store):
    with pytest.raises(KeyError):
        store.submit(9, answers(), NOW)


def test_owner_closes_survey(store):
    store.close(1, "hana")
    assert store.get(1).closed is True
    with pytest.raises(ValueError):
        store.submit(1, answers(), NOW)


def test_other_user_cannot_close(store):
    with pytest.raises(PermissionError):
        store.close(1, "omar")
    assert store.get(1).closed is False


def test_results_for_owner(store):
    store.submit(1, answers("pizza", 4, "great"), NOW)
    store.submit(1, answers("soup", 5, ""), datetime(2026, 12, 1, 12, 5))
    store.submit(1, answers("pizza", 2, "cold"), datetime(2026, 12, 1, 12, 10))
    assert store.results(1, "hana") == {
        "lunch": {"pizza": 2, "salad": 0, "soup": 1},
        "mood": 3.67,
        "notes": ["great", "", "cold"],
    }


def test_results_without_responses(store):
    assert store.results(1, "hana") == {"lunch": {"pizza": 0, "salad": 0, "soup": 0}, "mood": None, "notes": []}


def test_results_hidden_from_others(store):
    store.submit(1, answers(), NOW)
    with pytest.raises(PermissionError):
        store.results(1, "omar")
