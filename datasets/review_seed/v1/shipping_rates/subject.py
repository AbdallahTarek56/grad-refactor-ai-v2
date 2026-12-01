"""Parcel shipping prices by zone and weight band.

Weights are whole grams, prices are integer cents, dimensions are whole
centimetres. A parcel is charged on the larger of its actual and its
volumetric weight, rounded up to the next 100 g.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

HOME_COUNTRY = "EG"
ZONE_A = frozenset({"SA", "AE", "JO", "KW", "QA", "BH", "OM"})

# Upper limits of the weight bands in grams; each limit is inclusive.
BAND_LIMITS = (500, 1000, 2000, 5000)
ZONE_PRICES = {
    "DOMESTIC": (300, 450, 600, 900),
    "A": (800, 1200, 1700, 2500),
    "REST": (1500, 2200, 3000, 4500),
}
EXTRA_PER_KG = {"DOMESTIC": 100, "A": 300, "REST": 600}
MAX_GRAMS = 30000
VOLUMETRIC_DIVISOR = 5  # cm^3 per gram, i.e. 5000 cm^3 per kg


def zone_for(country: str) -> str:
    """Return the shipping zone for a two-letter country code.

    The code is case-insensitive and stripped. HOME_COUNTRY is 'DOMESTIC',
    countries in ZONE_A are 'A', every other country is 'REST'. An empty
    code raises ValueError.
    """
    code = country.strip().upper()
    if not code:
        raise ValueError("country code is empty")
    if code == HOME_COUNTRY:
        return "DOMESTIC"
    if code in ZONE_A:
        return "A"
    return "REST"


def volumetric_grams(length: int, width: int, height: int) -> int:
    """Return length*width*height / VOLUMETRIC_DIVISOR in grams, rounded up.

    Every dimension must be > 0, otherwise ValueError.
    """
    if length <= 0 or width <= 0 or height <= 0:
        raise ValueError("dimensions must be positive")
    volume = length * width * height
    return -(-volume // VOLUMETRIC_DIVISOR)


def chargeable_grams(actual: int, dims: tuple[int, int, int]) -> int:
    """Return max(actual, volumetric) rounded up to a multiple of 100 g.

    A weight that is already a multiple of 100 is unchanged. actual must be
    > 0, otherwise ValueError.
    """
    if actual <= 0:
        raise ValueError("weight must be positive")
    weight = max(actual, volumetric_grams(*dims))
    remainder = weight % 100
    if remainder:
        weight += 100 - remainder
    return weight


def band_price(zone: str, grams: int) -> int:
    """Return the base price in cents for a chargeable weight in a zone.

    The first band whose limit is >= grams sets the price. Above the last
    band, EXTRA_PER_KG is added for every started kilogram beyond it.
    grams must be within 1..MAX_GRAMS inclusive (ValueError otherwise) and
    an unknown zone raises KeyError.
    """
    prices = ZONE_PRICES[zone]
    if grams < 1 or grams > MAX_GRAMS:
        raise ValueError("weight outside the accepted range")
    for limit, price in zip(BAND_LIMITS, prices):
        if grams <= limit:
            return price
    extra = grams - BAND_LIMITS[-1]
    started_kg = (extra + 999) // 1000
    return prices[-1] + started_kg * EXTRA_PER_KG[zone]


def add_fuel_surcharge(cents: int, fuel_percent: str | Decimal) -> int:
    """Return cents plus fuel_percent % of it, rounded half up to a whole cent.

    fuel_percent must be >= 0, otherwise ValueError.
    """
    percent = Decimal(fuel_percent)
    if percent < 0:
        raise ValueError("fuel surcharge cannot be negative")
    surcharge = (Decimal(cents) * percent / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)
    return cents + int(surcharge)


def quote_parcel(country: str, actual: int, dims: tuple[int, int, int], fuel_percent: str = "0") -> int:
    """Return the full price in cents of one parcel: band price plus fuel surcharge."""
    zone = zone_for(country)
    return add_fuel_surcharge(band_price(zone, chargeable_grams(actual, dims)), fuel_percent)


class Shipment:
    """Several parcels going to the same country."""

    def __init__(self, country: str, fuel_percent: str = "0") -> None:
        self.zone = zone_for(country)
        self.country = country.strip().upper()
        self.fuel_percent = fuel_percent
        self.parcels: list[int] = []

    def add_parcel(self, actual: int, dims: tuple[int, int, int]) -> int:
        """Add a parcel and return its chargeable weight in grams.

        Raises ValueError (and adds nothing) if the parcel's chargeable weight
        is above MAX_GRAMS.
        """
        grams = chargeable_grams(actual, dims)
        if grams > MAX_GRAMS:
            raise ValueError("parcel too heavy")
        self.parcels.append(grams)
        return grams

    def total_cents(self) -> int:
        """Return the sum of every parcel priced on its own; 0 with no parcels."""
        total = 0
        for grams in self.parcels:
            total += add_fuel_surcharge(band_price(self.zone, grams), self.fuel_percent)
        return total

    def consolidated_cents(self) -> int:
        """Return the price if all parcels went as one parcel of their summed weight.

        Returns 0 with no parcels. Raises ValueError when the summed weight
        is above MAX_GRAMS.
        """
        if not self.parcels:
            return 0
        combined = band_price(self.zone, sum(self.parcels))
        return add_fuel_surcharge(combined, self.fuel_percent)

    def heaviest(self) -> int | None:
        """Return the index of the heaviest parcel (the first one on a tie), or None if empty."""
        best_index = None
        for index, grams in enumerate(self.parcels):
            if best_index is None or grams > self.parcels[best_index]:
                best_index = index
        return best_index
