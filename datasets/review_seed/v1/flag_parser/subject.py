"""A small command-line flag parser (long and short flags, typed values)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

KINDS = ("bool", "int", "str", "list")


class FlagError(ValueError):
    """Bad command-line input: unknown flag, missing or invalid value."""


@dataclass
class FlagSpec:
    """One declared flag. `dest` is the name with "-" replaced by "_"."""

    name: str
    short: str | None
    kind: str
    default: Any
    required: bool

    @property
    def dest(self) -> str:
        """The key used in parse() results: the name with "-" replaced by "_"."""
        return self.name.replace("-", "_")


def split_args(text: str) -> list[str]:
    """Split a command line into arguments on runs of whitespace.

    Single or double quotes group text (including spaces) and are removed;
    the other quote character is literal inside them. Adjacent quoted and
    plain text join into one argument ('a"b c"' -> 'ab c'). An empty pair
    of quotes gives an empty argument. Raises ValueError for an unclosed quote.
    """
    args: list[str] = []
    current: list[str] = []
    quote: str | None = None
    started = False
    for char in text:
        if quote is not None:
            if char == quote:
                quote = None
            else:
                current.append(char)
        elif char in "'\"":
            quote = char
            started = True
        elif char.isspace():
            if started:
                args.append("".join(current))
                current, started = [], False
        else:
            current.append(char)
            started = True
    if quote is not None:
        raise ValueError("unclosed quote")
    if started:
        args.append("".join(current))
    return args


def _valid_name(name: str) -> bool:
    return bool(name) and name[0].isalpha() and name.islower() and all(c.isalnum() or c == "-" for c in name)


class FlagParser:
    """Declare flags with add_flag(), then call parse(argv)."""

    def __init__(self) -> None:
        self._specs: dict[str, FlagSpec] = {}
        self._shorts: dict[str, str] = {}

    def add_flag(self, name: str, short: str | None = None, kind: str = "str",
                 default: Any = None, required: bool = False) -> FlagSpec:
        """Declare "--name" (and optionally "-s").

        The name must start with a lower-case letter and contain only
        lower-case letters, digits and "-". `short` is one ASCII letter.
        kind is "bool", "int", "str" or "list". Bool flags default to False
        and list flags to a fresh [] on every parse. Raises ValueError for
        an invalid name, short or kind, or a duplicate name or short.
        """
        if not _valid_name(name):
            raise ValueError(f"invalid flag name {name!r}")
        if kind not in KINDS:
            raise ValueError(f"unknown kind {kind!r}")
        if short is not None and (len(short) != 1 or not short.isascii() or not short.isalpha()):
            raise ValueError(f"invalid short flag {short!r}")
        if name in self._specs or (short is not None and short in self._shorts):
            raise ValueError(f"flag {name!r} or -{short} declared twice")
        if kind == "bool" and default is None:
            default = False
        spec = FlagSpec(name, short, kind, default, required)
        self._specs[name] = spec
        if short is not None:
            self._shorts[short] = name
        return spec

    def _convert(self, spec: FlagSpec, raw: str) -> Any:
        if spec.kind == "int":
            try:
                return int(raw)
            except ValueError:
                raise FlagError(f"--{spec.name} expects an integer, got {raw!r}") from None
        return raw

    def _store(self, values: dict[str, Any], spec: FlagSpec, raw: str) -> None:
        value = self._convert(spec, raw)
        if spec.kind == "list":
            values[spec.dest].append(value)
        else:
            values[spec.dest] = value

    def parse(self, argv: list[str]) -> tuple[dict[str, Any], list[str]]:
        """Parse arguments into ({dest: value}, positionals).

        Accepted forms: "--name value", "--name=value", "-s value", "-svalue",
        "--flag" / "--no-flag" for bools and grouped bool shorts like "-vq".
        A list flag collects every occurrence in order; other flags keep the
        last value. "--" ends flag parsing and a lone "-" is a positional.
        Raises FlagError for an unknown flag, a missing or bad value, a value
        given to a bool with "=", or a required flag that was not given.
        """
        values = {s.dest: ([] if s.kind == "list" else s.default) for s in self._specs.values()}
        seen: set[str] = set()
        positionals: list[str] = []
        index = 0
        while index < len(argv):
            arg = argv[index]
            index += 1
            if arg == "--":
                positionals.extend(argv[index:])
                break
            if arg.startswith("--"):
                name, eq, inline = arg[2:].partition("=")
                negated = name.startswith("no-") and name not in self._specs
                key = name[3:] if negated else name
                spec = self._specs.get(key)
                if spec is None or (negated and spec.kind != "bool"):
                    raise FlagError(f"unknown flag --{name}")
                seen.add(spec.name)
                if spec.kind == "bool":
                    if eq:
                        raise FlagError(f"--{name} does not take a value")
                    values[spec.dest] = not negated
                    continue
                if not eq:
                    if index >= len(argv):
                        raise FlagError(f"--{name} needs a value")
                    inline = argv[index]
                    index += 1
                self._store(values, spec, inline)
            elif arg.startswith("-") and len(arg) > 1:
                letters = arg[1:]
                for offset, letter in enumerate(letters):
                    if letter not in self._shorts:
                        raise FlagError(f"unknown flag -{letter}")
                    spec = self._specs[self._shorts[letter]]
                    seen.add(spec.name)
                    if spec.kind == "bool":
                        values[spec.dest] = True
                        continue
                    rest = letters[offset + 1 :]
                    if not rest:
                        if index >= len(argv):
                            raise FlagError(f"-{letter} needs a value")
                        rest = argv[index]
                        index += 1
                    self._store(values, spec, rest)
                    break
            else:
                positionals.append(arg)
        for spec in self._specs.values():
            if spec.required and spec.name not in seen:
                raise FlagError(f"--{spec.name} is required")
        return values, positionals

    def usage(self) -> str:
        """One line per flag, sorted by name: "  -s, --name <kind>" or "      --name <kind>".

        Bool flags show no "<kind>" and required flags end with " (required)".
        """
        lines = []
        for name in sorted(self._specs):
            spec = self._specs[name]
            prefix = f"-{spec.short}, " if spec.short else "    "
            line = f"  {prefix}--{name}"
            if spec.kind != "bool":
                line += f" <{spec.kind}>"
            if spec.required:
                line += " (required)"
            lines.append(line)
        return "\n".join(lines)
