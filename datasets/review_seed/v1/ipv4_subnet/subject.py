"""An IPv4 subnet calculator working on plain integers."""

from __future__ import annotations

from dataclasses import dataclass

MAX_ADDRESS = 2**32 - 1


def parse_ip(text: str) -> int:
    """Convert dotted-quad text such as "192.168.0.1" to a 32-bit integer.

    Exactly four decimal octets 0-255 are required; leading zeros ("010")
    and surrounding spaces inside the address are rejected, but spaces
    around the whole string are stripped. Raises ValueError otherwise.
    """
    parts = text.strip().split(".")
    if len(parts) != 4:
        raise ValueError(f"expected 4 octets in {text!r}")
    value = 0
    for part in parts:
        if not part.isdigit() or (len(part) > 1 and part[0] == "0"):
            raise ValueError(f"bad octet {part!r} in {text!r}")
        octet = int(part)
        if octet > 255:
            raise ValueError(f"octet {octet} is above 255")
        value = value * 256 + octet
    return value


def format_ip(value: int) -> str:
    """Convert a 32-bit integer to dotted-quad text; ValueError outside 0..2**32-1."""
    if value < 0 or value > MAX_ADDRESS:
        raise ValueError(f"{value} is not an IPv4 address")
    return ".".join(str((value >> shift) & 0xFF) for shift in (24, 16, 8, 0))


def prefix_to_mask(prefix: int) -> int:
    """Return the netmask for a prefix length 0-32 (inclusive) as an integer.

    /0 gives 0 and /32 gives 0xFFFFFFFF. Raises ValueError for other lengths.
    """
    if prefix < 0 or prefix > 32:
        raise ValueError(f"prefix {prefix} is outside 0-32")
    return (MAX_ADDRESS << (32 - prefix)) & MAX_ADDRESS


def mask_to_prefix(mask: str) -> int:
    """Return the prefix length of a dotted netmask such as "255.255.255.0".

    Raises ValueError when the mask's one-bits are not contiguous from the left.
    """
    value = parse_ip(mask)
    prefix = bin(value).count("1")
    if prefix_to_mask(prefix) != value:
        raise ValueError(f"{mask} is not a contiguous netmask")
    return prefix


@dataclass(frozen=True)
class Subnet:
    """A network address and prefix length; the address has no host bits set."""

    network: int
    prefix: int

    @classmethod
    def parse(cls, text: str, strict: bool = False) -> "Subnet":
        """Parse "a.b.c.d/p"; a missing "/p" means /32.

        With strict=False any host bits are cleared ("10.0.0.5/24" ->
        10.0.0.0/24); with strict=True they raise ValueError.
        """
        address, slash, prefix_text = text.strip().partition("/")
        prefix = 32
        if slash:
            if not prefix_text.isdigit():
                raise ValueError(f"bad prefix in {text!r}")
            prefix = int(prefix_text)
        mask = prefix_to_mask(prefix)
        value = parse_ip(address)
        if strict and value & ~mask & MAX_ADDRESS:
            raise ValueError(f"{text} has host bits set")
        return cls(value & mask, prefix)

    def __str__(self) -> str:
        return f"{format_ip(self.network)}/{self.prefix}"

    @property
    def size(self) -> int:
        """Total number of addresses, 2 ** (32 - prefix)."""
        return 1 << (32 - self.prefix)

    @property
    def broadcast(self) -> int:
        """The last address of the subnet."""
        return self.network + self.size - 1

    def usable_hosts(self) -> int:
        """Addresses usable by hosts: size - 2, except /31 gives 2 and /32 gives 1."""
        if self.prefix >= 31:
            return self.size
        return self.size - 2

    def host_range(self) -> tuple[str, str]:
        """Return (first, last) usable host as text.

        For /31 and /32 every address is usable, so the range is network ..
        broadcast; otherwise network + 1 .. broadcast - 1.
        """
        if self.prefix >= 31:
            return format_ip(self.network), format_ip(self.broadcast)
        return format_ip(self.network + 1), format_ip(self.broadcast - 1)

    def contains(self, address: str) -> bool:
        """Return True when `address` lies in network .. broadcast (both included)."""
        value = parse_ip(address)
        return self.network <= value <= self.broadcast

    def overlaps(self, other: "Subnet") -> bool:
        """Return True when the two subnets share at least one address."""
        return self.network <= other.broadcast and other.network <= self.broadcast

    def split(self, new_prefix: int) -> list["Subnet"]:
        """Divide into equal subnets of `new_prefix`, in address order.

        Raises ValueError when new_prefix is smaller than the current prefix
        or larger than 32. Splitting into the same prefix returns [self].
        """
        if new_prefix < self.prefix or new_prefix > 32:
            raise ValueError(f"cannot split /{self.prefix} into /{new_prefix}")
        step = 1 << (32 - new_prefix)
        count = 1 << (new_prefix - self.prefix)
        return [Subnet(self.network + i * step, new_prefix) for i in range(count)]


def smallest_cover(addresses: list[str]) -> Subnet:
    """Return the smallest subnet that contains every address in the list.

    One address gives a /32. Raises ValueError for an empty list.
    """
    if not addresses:
        raise ValueError("no addresses given")
    values = [parse_ip(a) for a in addresses]
    low, high = min(values), max(values)
    prefix = 32
    while prefix > 0 and (low & prefix_to_mask(prefix)) != (high & prefix_to_mask(prefix)):
        prefix -= 1
    return Subnet(low & prefix_to_mask(prefix), prefix)


PRIVATE_BLOCKS = (Subnet.parse("10.0.0.0/8"), Subnet.parse("172.16.0.0/12"), Subnet.parse("192.168.0.0/16"))


def is_private(address: str) -> bool:
    """Return True for addresses in 10.0.0.0/8, 172.16.0.0/12 or 192.168.0.0/16."""
    return any(block.contains(address) for block in PRIVATE_BLOCKS)
