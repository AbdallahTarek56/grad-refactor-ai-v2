import pytest

from subject import AnagramIndex, can_spell, is_anagram, letters_only, signature

WORDS = ["listen", "Silent", "enlist", "google", "Inlets", "tinsel", "cat", "act", "dog"]


def test_letters_only():
    assert letters_only("Dirty room!") == "dirtyroom"
    assert letters_only("123 ?") == ""


def test_signature():
    assert signature("Listen") == "eilnst"
    assert signature("Dirty Room") == signature("Dormitory")
    assert signature("") == ""


def test_is_anagram():
    assert is_anagram("listen", "Silent") is True
    assert is_anagram("Dormitory", "dirty room") is True
    assert is_anagram("abc", "abd") is False
    assert is_anagram("abc", "abcc") is False


def test_word_is_not_its_own_anagram():
    assert is_anagram("listen", "listen") is False
    assert is_anagram("Listen", "LISTEN!") is False
    assert is_anagram("", "") is False


def test_can_spell_counts_repeats():
    assert can_spell("tool", "otlo") is True
    assert can_spell("tool", "tol") is False
    assert can_spell("Ab", "b-a!") is True
    assert can_spell("", "x") is True


@pytest.fixture
def index():
    return AnagramIndex(WORDS)


def test_build_and_len(index):
    assert len(index) == 9
    assert len(AnagramIndex()) == 0


def test_add_rejects_duplicates_and_blank(index):
    assert index.add("LISTEN") is False
    assert index.add("  ") is False
    assert index.add("!!") is False
    assert len(index) == 9
    assert index.add(" TINSEL ") is False
    assert index.add("god") is True
    assert len(index) == 10


def test_add_keeps_original_spelling():
    idx = AnagramIndex()
    idx.add("  Night ")
    assert idx.groups == {"ghint": ["Night"]}


def test_anagrams_of(index):
    assert index.anagrams_of("listen") == ["enlist", "Inlets", "Silent", "tinsel"]
    assert index.anagrams_of("tac") == ["act", "cat"]
    assert index.anagrams_of("xyz") == []
    assert index.anagrams_of("dog") == []


def test_remove(index):
    assert index.remove("SILENT") is True
    assert len(index) == 8
    assert index.remove("silent") is False
    assert "Silent" not in index.anagrams_of("listen")


def test_remove_drops_empty_group(index):
    assert index.remove("dog") is True
    assert "dgo" not in index.groups
    assert index.remove("cow") is False


def test_families(index):
    assert index.families() == [
        ["enlist", "Inlets", "listen", "Silent", "tinsel"],
        ["act", "cat"],
    ]


def test_families_min_size(index):
    assert index.families(6) == []
    assert index.families(5) == [["enlist", "Inlets", "listen", "Silent", "tinsel"]]
    assert [g[0] for g in index.families(1)] == ["enlist", "act", "dog", "google"]


def test_families_equal_size_ordered_by_first_word():
    idx = AnagramIndex(["god", "dog", "tac", "cat"])
    assert idx.families() == [["cat", "tac"], ["dog", "god"]]


def test_spellable(index):
    assert index.spellable("tacod") == ["act", "cat"]
    assert index.spellable("dogtac") == ["act", "cat", "dog"]
    assert index.spellable("zzz") == []


def test_spellable_length_order_and_minimum():
    idx = AnagramIndex(["at", "cat", "act", "a"])
    assert idx.spellable("tac") == ["act", "cat", "at", "a"]
    assert idx.spellable("tac", min_length=2) == ["act", "cat", "at"]
    assert idx.spellable("tac", min_length=3) == ["act", "cat"]


def test_punctuated_word_is_a_separate_entry():
    idx = AnagramIndex(["tinsel"])
    assert idx.add("tinsel!") is True
    assert idx.anagrams_of("tinsel") == ["tinsel!"]
    assert len(idx) == 2


def test_remove_wrong_case_and_padding():
    idx = AnagramIndex(["Night", "thing"])
    assert idx.remove("  NIGHT ") is True
    assert idx.groups == {"ghint": ["thing"]}


def test_indexes_do_not_share_groups():
    first = AnagramIndex()
    second = AnagramIndex()
    first.add("cat")
    assert second.groups == {}
    assert len(second) == 0
