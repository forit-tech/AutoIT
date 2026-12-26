"""Сценарные расходы в рублях. Все исходные значения вводит пользователь."""
from decimal import Decimal, ROUND_HALF_UP
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Amount = Annotated[Decimal, Field(ge=0, le=99999999999, decimal_places=2, allow_inf_nan=False)]
ANNUAL = ("maintenance", "insurance", "tax", "repair", "other")


class Car(BaseModel):
    model_config = ConfigDict(extra="forbid")
    modification_id: int = Field(strict=True, gt=0, le=2147483647)
    purchase: Amount | None = None
    consumption: Amount | None = Field(None, le=1000)
    fuel_price: Amount | None = Field(None, le=100000)
    maintenance: Amount | None = None
    insurance: Amount | None = None
    tax: Amount | None = None
    repair: Amount | None = None
    other: Amount | None = None
    resale: Amount | None = None


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")
    years: Literal[1, 3, 5]
    annual_km: int = Field(strict=True, ge=0, le=1000000)
    cars: list[Car] = Field(min_length=2, max_length=3)

    @model_validator(mode="after")
    def distinct(self):
        if len({c.modification_id for c in self.cars}) != len(self.cars):
            raise ValueError("Выберите разные модификации")
        return self


def money(value):
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def calculate(scenario: Scenario):
    years = scenario.years
    km = scenario.annual_km * years
    results = []
    for car in scenario.cars:
        parts = {"purchase": car.purchase, "fuel": None}
        if car.consumption is not None and car.fuel_price is not None:
            parts["fuel"] = money(km * car.consumption * car.fuel_price / 100)
        for key in ANNUAL:
            amount = getattr(car, key)
            parts[key] = amount * years if amount is not None else None
        subtotal = sum((x for x in parts.values() if x is not None), start=Decimal(0))
        outflow = money(subtotal) if None not in parts.values() else None
        net = outflow - car.resale if outflow is not None and car.resale is not None else None
        results.append(dict(
            modification_id=car.modification_id, components=parts, resale=car.resale,
            missing=[k for k, v in car.model_dump().items() if v is None],
            known_outflow=money(subtotal) if any(v is not None for v in parts.values()) else None,
            total_outflow=outflow, net_cost=net,
            per_year=money(net / years) if net is not None else None,
            per_month=money(net / (years * 12)) if net is not None else None,
            per_km=money(net / km) if net is not None and km else None,
        ))
    complete = all(r["net_cost"] is not None for r in results)
    for result in results:
        result["difference"] = result["net_cost"] - results[0]["net_cost"] if complete else None
    return dict(years=years, distance=km, complete=complete, results=results)
