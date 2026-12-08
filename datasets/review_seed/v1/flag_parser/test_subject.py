import pytest

from subject import FlagError, FlagParser, split_args


def make():
    parser = FlagParser()
    parser.add_flag("verbose", short="v", kind="bool")
    parser.add_flag("quiet", short="q", kind="bool")
    parser.add_flag("count", short="n", kind="int", default=1)
    parser.add_flag("output-file", short="o")
    parser.add_flag("tag", short="t", kind="list")
    return parser


def test_defaults():
    values, rest = make().parse([])
    assert values == {"verbose": False, "quiet": False, "count": 1, "output_file": None, "tag": []}
    assert rest == []


def test_long_forms():
    values, _ = make().parse(["--count", "5", "--output-file=out.txt", "--verbose"])
    assert values["count"] == 5
    assert values["output_file"] == "out.txt"
    assert values["verbose"] is True


def test_negated_bool():
    values, _ = make().parse(["--verbose", "--no-verbose"])
    assert values["verbose"] is False


def test_negation_only_for_bools():
    with pytest.raises(FlagError):
        make().parse(["--no-count"])


def test_short_forms_and_attached_value():
    values, _ = make().parse(["-n", "3", "-oresult.txt"])
    assert values["count"] == 3
    assert values["output_file"] == "result.txt"


def test_grouped_short_bools_with_value_last():
    values, _ = make().parse(["-vqn7"])
    assert values["verbose"] is True
    assert values["quiet"] is True
    assert values["count"] == 7


def test_grouped_short_value_from_next_arg():
    values, rest = make().parse(["-vn", "4", "file"])
    assert values["count"] == 4
    assert rest == ["file"]


def test_last_value_wins_and_list_collects():
    values, _ = make().parse(["-n", "1", "--count=2", "-t", "a", "--tag", "b", "--tag=c"])
    assert values["count"] == 2
    assert values["tag"] == ["a", "b", "c"]


def test_positionals_double_dash_and_lone_dash():
    values, rest = make().parse(["in.txt", "-", "-v", "--", "--count", "-q"])
    assert rest == ["in.txt", "-", "--count", "-q"]
    assert values["verbose"] is True
    assert values["count"] == 1


def test_value_may_start_with_dash():
    values, _ = make().parse(["--count", "-3"])
    assert values["count"] == -3


def test_equals_value_can_be_empty_or_contain_equals():
    values, _ = make().parse(["--output-file=", "-t", "k=v"])
    assert values["output_file"] == ""
    assert values["tag"] == ["k=v"]


def test_errors():
    parser = make()
    with pytest.raises(FlagError):
        parser.parse(["--nope"])
    with pytest.raises(FlagError):
        parser.parse(["-x"])
    with pytest.raises(FlagError):
        parser.parse(["--count"])
    with pytest.raises(FlagError):
        parser.parse(["-n"])
    with pytest.raises(FlagError):
        parser.parse(["--count", "ten"])
    with pytest.raises(FlagError):
        parser.parse(["--verbose=yes"])


def test_flag_error_is_value_error():
    with pytest.raises(ValueError):
        make().parse(["--nope"])


def test_required_flag():
    parser = FlagParser()
    parser.add_flag("name", required=True)
    with pytest.raises(FlagError):
        parser.parse([])
    assert parser.parse(["--name", "x"])[0] == {"name": "x"}


def test_list_default_not_shared_between_parses():
    parser = make()
    first, _ = parser.parse(["-t", "a"])
    second, _ = parser.parse([])
    assert first["tag"] == ["a"]
    assert second["tag"] == []


def test_add_flag_validation():
    parser = FlagParser()
    for bad in ["", "Verbose", "1st", "with_underscore", "a b"]:
        with pytest.raises(ValueError):
            parser.add_flag(bad)
    with pytest.raises(ValueError):
        parser.add_flag("x", kind="float")
    with pytest.raises(ValueError):
        parser.add_flag("x", short="ab")
    with pytest.raises(ValueError):
        parser.add_flag("x", short="1")


def test_add_flag_duplicates():
    parser = FlagParser()
    parser.add_flag("alpha", short="a")
    with pytest.raises(ValueError):
        parser.add_flag("alpha")
    with pytest.raises(ValueError):
        parser.add_flag("beta", short="a")
    assert parser.add_flag("beta", short="b").dest == "beta"


def test_bool_default_and_dest():
    parser = FlagParser()
    spec = parser.add_flag("dry-run", kind="bool")
    assert spec.default is False
    assert spec.dest == "dry_run"


def test_usage():
    parser = FlagParser()
    parser.add_flag("zeta", kind="int", required=True)
    parser.add_flag("alpha", short="a", kind="bool")
    parser.add_flag("mid", short="m", kind="list")
    assert parser.usage() == "  -a, --alpha\n  -m, --mid <list>\n      --zeta <int> (required)"


def test_split_args():
    assert split_args("  run  -v --name 'a b'  ") == ["run", "-v", "--name", "a b"]
    assert split_args("say \"it's\" ok") == ["say", "it's", "ok"]
    assert split_args('a"b c"d') == ["ab cd"]
    assert split_args("x '' y") == ["x", "", "y"]
    assert split_args("") == []
    assert split_args("   ") == []


def test_split_args_unclosed():
    with pytest.raises(ValueError):
        split_args("echo 'oops")


def test_split_args_feeds_parser():
    values, rest = make().parse(split_args("-v --output-file 'my file.txt' in"))
    assert values["output_file"] == "my file.txt"
    assert rest == ["in"]
