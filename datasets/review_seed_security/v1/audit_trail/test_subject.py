import json
from datetime import datetime, timedelta

import pytest

from subject import AuditTrail, Record, Viewer

KEY = b"a" * 32
T0 = datetime(2026, 12, 1, 10, 0)
AUDITOR = Viewer("ida", "auditor")
ADMIN = Viewer("root", "admin")
MANAGER = Viewer("max", "manager", frozenset({"ana", "ben"}))
ANA = Viewer("ana", "staff")
CY = Viewer("cy", "staff")


@pytest.fixture
def trail():
    t = AuditTrail(KEY)
    t.record("ana", "login", "portal", T0)
    t.record("ben", "update", "invoice:7", T0 + timedelta(minutes=1), "amount 10 -> 12")
    t.record("cy", "delete", "invoice:7", T0 + timedelta(minutes=2))
    t.record("ana", "export", "report:q4", T0 + timedelta(minutes=3))
    return t


def test_key_length():
    with pytest.raises(ValueError):
        AuditTrail(b"short")


def test_record_validation(trail):
    with pytest.raises(ValueError):
        trail.record("", "login", "x", T0)
    with pytest.raises(ValueError):
        trail.record("ana", "login", "t" * 81, T0)
    with pytest.raises(ValueError):
        trail.record("ana", "note", "x", T0, "d" * 501)


def test_own_history(trail):
    records = trail.history_of(ANA, "ana")
    assert [(r.action, r.target) for r in records] == [("login", "portal"), ("export", "report:q4")]
    assert records[0].at == "2026-12-01T10:00:00"
    assert trail.count_for(ANA, "ana") == 2


def test_staff_cannot_see_others(trail):
    with pytest.raises(PermissionError):
        trail.history_of(ANA, "ben")
    with pytest.raises(PermissionError):
        trail.count_for(CY, "ana")
    with pytest.raises(PermissionError):
        trail.on_target(ANA, "invoice:7")


def test_manager_sees_only_team(trail):
    assert len(trail.history_of(MANAGER, "ben")) == 1
    with pytest.raises(PermissionError):
        trail.history_of(MANAGER, "cy")


def test_full_access_roles(trail):
    assert len(trail.history_of(ADMIN, "cy")) == 1
    assert [r.actor for r in trail.on_target(AUDITOR, "invoice:7")] == ["ben", "cy"]


def test_paging(trail):
    for i in range(60):
        trail.record("dan", "view", f"doc:{i}", T0)
    dan = Viewer("dan", "staff")
    assert len(trail.history_of(dan, "dan")) == 50
    assert [r.target for r in trail.history_of(dan, "dan", page=1)][:2] == ["doc:50", "doc:51"]
    assert trail.history_of(dan, "dan", page=2) == []
    with pytest.raises(ValueError):
        trail.history_of(dan, "dan", page=-1)


def test_quotes_are_stored_literally(trail):
    trail.record("O'Brien", "rename", "x' OR '1'='1", T0, "it's")
    obrien = Viewer("O'Brien", "staff")
    [rec] = trail.history_of(obrien, "O'Brien")
    assert (rec.target, rec.detail) == ("x' OR '1'='1", "it's")
    assert [r.actor for r in trail.on_target(AUDITOR, "x' OR '1'='1")] == ["O'Brien"]


def test_injection_strings_find_nothing(trail):
    for text in ("x' OR '1'='1", "' OR 1=1 --", "ana' --"):
        assert trail.history_of(AUDITOR, text) == []
        assert trail.on_target(AUDITOR, text) == []
        assert trail.count_for(AUDITOR, text) == 0


def test_chain_intact(trail):
    assert trail.verify_chain() is None
    assert AuditTrail(KEY).verify_chain() is None


def test_edited_row_breaks_chain(trail):
    trail.conn.execute("UPDATE records SET detail = 'amount 10 -> 11' WHERE id = 2")
    assert trail.verify_chain() == 2


def test_deleted_row_breaks_chain(trail):
    trail.conn.execute("DELETE FROM records WHERE id = 2")
    assert trail.verify_chain() == 3


def test_forged_mac_with_other_key(trail):
    other = AuditTrail(b"b" * 32)
    other.record("ana", "login", "portal", T0)
    forged = other.conn.execute("SELECT mac FROM records").fetchone()[0]
    trail.conn.execute("UPDATE records SET mac = ? WHERE id = 1", (forged,))
    assert trail.verify_chain() == 1


def test_export_only_for_auditors(trail):
    for viewer in (ADMIN, MANAGER, ANA):
        with pytest.raises(PermissionError):
            trail.export_json(viewer)
    data = json.loads(trail.export_json(AUDITOR))
    assert len(data) == 4
    assert data[1] == {
        "id": 2, "at": "2026-12-01T10:01:00", "actor": "ben", "action": "update",
        "target": "invoice:7", "detail": "amount 10 -> 12", "mac": data[1]["mac"],
    }


def test_import_round_trip(trail):
    copy = AuditTrail(KEY)
    assert copy.import_json(trail.export_json(AUDITOR)) == 4
    assert copy.verify_chain() is None
    assert copy.history_of(AUDITOR, "ana") == trail.history_of(AUDITOR, "ana")


def test_import_rejects_altered_export(trail):
    data = json.loads(trail.export_json(AUDITOR))
    data[2]["actor"] = "ana"
    copy = AuditTrail(KEY)
    with pytest.raises(ValueError):
        copy.import_json(json.dumps(data))
    assert copy.history_of(AUDITOR, "ana") == []


@pytest.mark.parametrize("text", ["__import__('os').getcwd()", "().__class__", '[{"id": 1}]', "[1, 2]"])
def test_import_rejects_non_exports(text):
    with pytest.raises(ValueError):
        AuditTrail(KEY).import_json(text)


def test_import_needs_empty_trail(trail):
    with pytest.raises(ValueError):
        trail.import_json("[]")
    assert isinstance(trail.history_of(AUDITOR, "ana")[0], Record)
