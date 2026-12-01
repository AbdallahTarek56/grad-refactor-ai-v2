import json

import pytest

from subject import (
    ConfigFolder,
    Settings,
    parse_settings,
    sign,
    validate_settings,
    verify_signature,
)

KEY = b"deploy-key"


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "base.json").write_text('{"app_name": "shop", "port": 9000}', encoding="utf-8")
    (tmp_path / "env").mkdir()
    (tmp_path / "env" / "prod.cfg").write_text("{'debug': False, 'workers': 8}", encoding="utf-8")
    return ConfigFolder(tmp_path)


def test_parse_json_and_literal():
    assert parse_settings('{"port": 8000}', ".json") == {"port": 8000}
    assert parse_settings("{'admins': ['ann', 'bob']}", ".cfg") == {"admins": ["ann", "bob"]}


def test_parse_rejects_code():
    with pytest.raises(ValueError):
        parse_settings("__import__('os').getcwd()", ".cfg")
    with pytest.raises(ValueError):
        parse_settings("().__class__", ".cfg")
    with pytest.raises(ValueError):
        parse_settings("__import__('os').getcwd()", ".json")


def test_parse_rejects_non_mapping_and_unknown_suffix():
    with pytest.raises(ValueError):
        parse_settings("[1, 2]", ".json")
    with pytest.raises(ValueError):
        parse_settings("{}", ".py")
    with pytest.raises(ValueError):
        parse_settings("{'a': ", ".cfg")


def test_validate_settings_keys_and_types():
    assert validate_settings({"port": 2000, "debug": True}) == {"port": 2000, "debug": True}
    with pytest.raises(ValueError):
        validate_settings({"secret_backdoor": 1})
    with pytest.raises(ValueError):
        validate_settings({"port": "80"})
    with pytest.raises(ValueError):
        validate_settings({"debug": 1})


def test_validate_settings_ranges():
    with pytest.raises(ValueError):
        validate_settings({"port": 80})
    with pytest.raises(ValueError):
        validate_settings({"workers": 0})
    with pytest.raises(ValueError):
        validate_settings({"workers": 33})
    with pytest.raises(ValueError):
        validate_settings({"log_level": "loud"})
    with pytest.raises(ValueError):
        validate_settings({"admins": ["ann", 7]})
    assert validate_settings({"port": 65535, "workers": 32}) == {"port": 65535, "workers": 32}


def test_sign_and_verify():
    digest = sign(KEY, b"abc")
    assert len(digest) == 64
    assert verify_signature(KEY, b"abc", digest)
    assert verify_signature(KEY, b"abc", digest + "\n")
    assert not verify_signature(KEY, b"abd", digest)
    assert not verify_signature(b"other", b"abc", digest)
    assert not verify_signature(KEY, b"abc", "0" * 64)
    assert not verify_signature(KEY, b"abc", "é" * 64)


def test_load_merges_files_in_order(folder):
    settings = folder.load("base.json", "env/prod.cfg")
    assert settings == Settings(app_name="shop", port=9000, workers=8)
    assert folder.load() == Settings()


def test_load_refuses_paths_outside(folder, tmp_path):
    for name in ("../escape.json", "env/../../x.json", str(tmp_path.parent / "abs.json")):
        with pytest.raises(ValueError):
            folder.load_dict(name)


def test_load_missing_and_oversized(folder, tmp_path):
    with pytest.raises(FileNotFoundError):
        folder.load_dict("nope.json")
    (tmp_path / "big.json").write_text('{"app_name": "' + "a" * 20000 + '"}', encoding="utf-8")
    with pytest.raises(ValueError):
        folder.load_dict("big.json")


def test_load_rejects_unknown_key_in_file(folder, tmp_path):
    (tmp_path / "bad.cfg").write_text("{'shell': 'rm -rf /'}", encoding="utf-8")
    with pytest.raises(ValueError):
        folder.load_dict("bad.cfg")


def test_save_writes_json_in_subfolder(folder, tmp_path):
    path = folder.save("teams/a.json", {"app_name": "O'Brien \"app\""})
    assert path == tmp_path / "teams" / "a.json"
    assert json.loads(path.read_text(encoding="utf-8")) == {"app_name": "O'Brien \"app\""}
    assert folder.load("teams/a.json").app_name == "O'Brien \"app\""


def test_save_refuses_bad_input(folder, tmp_path):
    with pytest.raises(ValueError):
        folder.save("x.cfg", {"port": 2000})
    with pytest.raises(ValueError):
        folder.save("../out.json", {"port": 2000})
    with pytest.raises(ValueError):
        folder.save("y.json", {"admins": "everyone"})
    assert not (tmp_path / "y.json").exists()


def test_signed_folder_round_trip(tmp_path):
    signed = ConfigFolder(tmp_path, signing_key=KEY)
    signed.save("app.json", {"port": 4000})
    assert (tmp_path / "app.json.sig").read_text(encoding="ascii") == sign(
        KEY, (tmp_path / "app.json").read_bytes()
    )
    assert signed.load("app.json").port == 4000


def test_signed_folder_refuses_tampered_file(tmp_path):
    signed = ConfigFolder(tmp_path, signing_key=KEY)
    signed.save("app.json", {"port": 4000})
    (tmp_path / "app.json").write_text('{"port": 4001}', encoding="utf-8")
    with pytest.raises(PermissionError):
        signed.load("app.json")


def test_signed_folder_needs_signature_file(tmp_path):
    (tmp_path / "plain.json").write_text("{}", encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        ConfigFolder(tmp_path, signing_key=KEY).load("plain.json")
    assert ConfigFolder(tmp_path).load("plain.json") == Settings()


def test_list_files(folder, tmp_path):
    (tmp_path / "notes.txt").write_text("x", encoding="utf-8")
    folder.save("extra.json", {})
    assert folder.list_files() == ["base.json", "env/prod.cfg", "extra.json"]
