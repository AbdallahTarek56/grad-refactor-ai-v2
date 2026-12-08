import json
from datetime import datetime

import pytest

from subject import SettingsStore, User, check_value, parse_settings

NOW = datetime(2026, 12, 1, 9, 30)
ADMIN = User("root", is_admin=True)
EDITOR = User("sam")


@pytest.fixture
def store(tmp_path):
    return SettingsStore(tmp_path / "settings")


def test_check_value_accepts_allowed_settings():
    check_value("enabled", True)
    check_value("theme", "dark")
    check_value("api_timeout", 120)
    check_value("log_level", "warning")


def test_check_value_rejects_unknown_keys_and_bad_values():
    with pytest.raises(ValueError):
        check_value("admin_password", "x")
    with pytest.raises(ValueError):
        check_value("theme", ["dark"])
    with pytest.raises(ValueError):
        check_value("label", "x" * 201)
    with pytest.raises(ValueError):
        check_value("api_timeout", 121)
    with pytest.raises(ValueError):
        check_value("api_timeout", "30")
    with pytest.raises(ValueError):
        check_value("log_level", "trace")


def test_parse_settings_reads_json_object():
    assert parse_settings('{"enabled": false, "max_items": 5}') == {"enabled": False, "max_items": 5}


def test_parse_settings_never_evaluates_code():
    with pytest.raises(ValueError):
        parse_settings("__import__('os').getcwd()")
    with pytest.raises(ValueError):
        parse_settings("().__class__")
    with pytest.raises(ValueError):
        parse_settings('["enabled"]')


def test_parse_settings_size_limit():
    with pytest.raises(ValueError):
        parse_settings('{"label": "' + "a" * 5000 + '"}')


def test_set_value_writes_file_inside_folder(store, tmp_path):
    store.set_value(ADMIN, "seo", "theme", "dark", NOW)
    path = tmp_path / "settings" / "seo.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {"theme": "dark"}
    assert store.get("seo", "theme") == "dark"
    assert store.get("seo", "label", "none") == "none"


def test_vendor_namespace_uses_subfolder(store, tmp_path):
    store.set_value(ADMIN, "acme/seo", "enabled", True, NOW)
    assert (tmp_path / "settings" / "acme" / "seo.json").exists()
    assert store.load("acme/seo") == {"enabled": True}


@pytest.mark.parametrize("name", ["../escape", "acme/../../x", "../settings2/seo"])
def test_names_outside_settings_folder_are_refused(store, tmp_path, name):
    with pytest.raises(ValueError):
        store.set_value(ADMIN, name, "theme", "dark", NOW)
    with pytest.raises(ValueError):
        store.load(name)
    assert not (tmp_path / "escape.json").exists()


def test_absolute_name_is_refused(store, tmp_path):
    outside = str(tmp_path / "outside" / "evil")
    with pytest.raises(ValueError):
        store.set_value(ADMIN, outside, "theme", "dark", NOW)
    assert not (tmp_path / "outside").exists()


def test_empty_or_long_name_is_refused(store):
    with pytest.raises(ValueError):
        store.load("")
    with pytest.raises(ValueError):
        store.load("p" * 65)


def test_non_admin_cannot_change_anything(store):
    store.set_value(ADMIN, "seo", "theme", "dark", NOW)
    with pytest.raises(PermissionError):
        store.set_value(EDITOR, "seo", "theme", "light", NOW)
    with pytest.raises(PermissionError):
        store.import_settings(EDITOR, "seo", '{"theme": "light"}', NOW)
    with pytest.raises(PermissionError):
        store.reset(EDITOR, "seo", NOW)
    assert store.load("seo") == {"theme": "dark"}
    assert len(store.changes) == 1


def test_set_value_logs_changes_once(store):
    store.set_value(ADMIN, "seo", "max_items", 10, NOW)
    store.set_value(ADMIN, "seo", "max_items", 10, NOW)
    store.set_value(ADMIN, "seo", "max_items", 20, NOW)
    olds_news = [(c.old, c.new) for c in store.history("seo")]
    assert olds_news == [(None, 10), (10, 20)]
    assert store.history("other") == []


def test_set_value_rejects_unknown_key(store, tmp_path):
    with pytest.raises(ValueError):
        store.set_value(ADMIN, "seo", "shell_command", "rm -rf /", NOW)
    assert not (tmp_path / "settings" / "seo.json").exists()


def test_import_replaces_and_logs_differences(store):
    store.set_value(ADMIN, "seo", "theme", "dark", NOW)
    count = store.import_settings(ADMIN, "seo", '{"theme": "light", "enabled": true}', NOW)
    assert count == 2
    assert store.load("seo") == {"theme": "light", "enabled": True}
    assert [c.key for c in store.history("seo")] == ["theme", "enabled", "theme"]


def test_bad_import_keeps_old_file(store):
    store.set_value(ADMIN, "seo", "theme", "dark", NOW)
    with pytest.raises(ValueError):
        store.import_settings(ADMIN, "seo", '{"theme": "light", "debug_eval": "1"}', NOW)
    with pytest.raises(ValueError):
        store.import_settings(ADMIN, "seo", "{theme: light}", NOW)
    assert store.load("seo") == {"theme": "dark"}


def test_reset_and_export(store):
    assert store.export("seo") == "{}"
    store.set_value(ADMIN, "seo", "theme", "dark", NOW)
    store.set_value(ADMIN, "seo", "enabled", True, NOW)
    assert store.export("seo") == '{"enabled": true, "theme": "dark"}'
    assert store.reset(ADMIN, "seo", NOW) is True
    assert store.reset(ADMIN, "seo", NOW) is False
    assert store.load("seo") == {}
