"""Home battery planner: charge in cheap hours, discharge in expensive ones."""

from __future__ import annotations

from dataclasses import dataclass

ACTIONS = ("charge", "discharge", "idle")


@dataclass
class Battery:
    capacity_kwh: float
    max_charge_kw: float
    max_discharge_kw: float
    charge_efficiency: float = 0.9
    min_soc_pct: float = 10.0
    stored_kwh: float = 0.0
    discharged_total_kwh: float = 0.0

    def __post_init__(self) -> None:
        if self.capacity_kwh <= 0:
            raise ValueError("capacity must be positive")
        if not 0 <= self.stored_kwh <= self.capacity_kwh:
            raise ValueError("stored energy outside capacity")

    @property
    def soc_pct(self) -> float:
        """Return state of charge as a percent of capacity, rounded to 1 decimal."""
        return round(100 * self.stored_kwh / self.capacity_kwh, 1)

    @property
    def usable_kwh(self) -> float:
        """Return energy above the minimum state of charge (never below 0)."""
        return max(0.0, self.stored_kwh - self.capacity_kwh * self.min_soc_pct / 100)

    def charge(self, power_kw: float, hours: float) -> float:
        """Charge from the grid and return kWh drawn from the grid, rounded to 3 decimals.

        Power is capped at max_charge_kw. Only charge_efficiency of what is drawn
        is stored, and the draw is reduced so storage never exceeds capacity.
        Negative power or hours raise ValueError.
        """
        if power_kw < 0 or hours < 0:
            raise ValueError("power and hours must not be negative")
        drawn = min(power_kw, self.max_charge_kw) * hours
        room = self.capacity_kwh - self.stored_kwh
        if drawn * self.charge_efficiency > room:
            drawn = room / self.charge_efficiency
        self.stored_kwh += drawn * self.charge_efficiency
        return round(drawn, 3)

    def discharge(self, power_kw: float, hours: float) -> float:
        """Deliver energy and return kWh delivered, rounded to 3 decimals.

        Power is capped at max_discharge_kw and delivery stops at the minimum
        state of charge. The delivered amount is added to discharged_total_kwh.
        Negative power or hours raise ValueError.
        """
        if power_kw < 0 or hours < 0:
            raise ValueError("power and hours must not be negative")
        delivered = min(min(power_kw, self.max_discharge_kw) * hours, self.usable_kwh)
        self.stored_kwh -= delivered
        self.discharged_total_kwh += delivered
        return round(delivered, 3)

    def equivalent_cycles(self) -> float:
        """Return discharged_total_kwh / capacity_kwh rounded to 2 decimals."""
        return round(self.discharged_total_kwh / self.capacity_kwh, 2)


def plan_by_price(prices: list[float], cheap: float, expensive: float) -> list[str]:
    """Return one action per hour: "charge" when price <= cheap, "discharge" when price >= expensive, else "idle".

    Raises ValueError unless cheap is strictly below expensive.
    """
    if cheap >= expensive:
        raise ValueError("cheap threshold must be below expensive threshold")
    actions = []
    for price in prices:
        if price <= cheap:
            actions.append("charge")
        elif price >= expensive:
            actions.append("discharge")
        else:
            actions.append("idle")
    return actions


def cheapest_hours(prices: list[float], count: int) -> list[int]:
    """Return the indexes of the `count` cheapest hours, listed in ascending hour order.

    Equal prices prefer the earlier hour. count larger than the list returns all
    hours; count of 0 or less returns an empty list.
    """
    if count <= 0:
        return []
    ranked = sorted(range(len(prices)), key=lambda hour: (prices[hour], hour))
    return sorted(ranked[:count])


def plan_cheapest(prices: list[float], charge_hours: int, discharge_hours: int) -> list[str]:
    """Return actions that charge in the `charge_hours` cheapest hours and discharge in the most expensive ones.

    Most expensive hours prefer the later hour on equal prices. An hour picked for
    charging is never also picked for discharging. Other hours are "idle".
    """
    actions = ["idle"] * len(prices)
    for hour in cheapest_hours(prices, charge_hours):
        actions[hour] = "charge"
    ranked = sorted(range(len(prices)), key=lambda hour: (-prices[hour], -hour))
    picked = 0
    for hour in ranked:
        if picked >= discharge_hours:
            break
        if actions[hour] == "idle":
            actions[hour] = "discharge"
            picked += 1
    return actions


def simulate_cost(battery: Battery, prices: list[float], actions: list[str], load_kw: list[float]) -> float:
    """Run one-hour steps on `battery` and return the grid cost, rounded to 2 decimals.

    "charge" draws max_charge_kw on top of the load; "discharge" covers the load
    up to max_discharge_kw; "idle" buys the load. The battery state is changed.
    Lists of different lengths or an unknown action raise ValueError.
    """
    if not len(prices) == len(actions) == len(load_kw):
        raise ValueError("prices, actions and load must have the same length")
    cost = 0.0
    for price, action, load in zip(prices, actions, load_kw):
        if action not in ACTIONS:
            raise ValueError(f"unknown action: {action!r}")
        grid = load
        if action == "charge":
            grid += battery.charge(battery.max_charge_kw, 1)
        elif action == "discharge":
            grid -= battery.discharge(load, 1)
        cost += grid * price
    return round(cost, 2)
