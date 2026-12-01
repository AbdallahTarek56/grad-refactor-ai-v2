import pytest

from boatyard.documents import DocumentStore, checksum


def test_save_and_read_back(tmp_path):
    store = DocumentStore(tmp_path)
    store.save("B-7", "survey-2026.pdf", b"%PDF survey")
    assert store.read("B-7", "survey-2026.pdf") == b"%PDF survey"
    assert store.names("B-7") == ["survey-2026.pdf"]


def test_save_keeps_only_the_file_name(tmp_path):
    store = DocumentStore(tmp_path)
    path = store.save("B-7", "C:/Users/ann/Desktop/insurance.pdf", b"cover")
    assert path == tmp_path / "B-7" / "insurance.pdf"


def test_invalid_boat_id_is_rejected(tmp_path):
    with pytest.raises(ValueError):
        DocumentStore(tmp_path).save("../B-7", "a.pdf", b"x")


def test_duplicates_are_grouped(tmp_path):
    store = DocumentStore(tmp_path)
    store.save("B-7", "hull.jpg", b"photo")
    store.save("B-7", "hull-copy.jpg", b"photo")
    store.save("B-7", "deck.jpg", b"other")
    assert store.duplicates("B-7") == [["hull-copy.jpg", "hull.jpg"]]


def test_checksum_is_stable():
    assert checksum(b"abc") == checksum(b"abc")
    assert checksum(b"abc") != checksum(b"abd")
