"""Cifrele despre oameni: pragul de 10 telefoane și trecerea de la telefoane la oameni."""

from collections.abc import Iterable, Mapping

from festflow import schemas

# Sub atâtea telefoane, o cifră se ascunde; zero rămâne zero.
MIN_GROUP = 10

Factors = Mapping[schemas.Audience, float]

# Fără citiri de la senzori nu există reper, deci un telefon înseamnă un om (`basis: none`).
NO_REFERENCE: Factors = {"ticket": 1.0, "promenade": 1.0}


def is_hidden(devices: int) -> bool:
    return 0 < devices < MIN_GROUP


def rounded(value: float) -> int:
    """Rotunjire obișnuită: jumătățile urcă. `round` din Python le duce la numărul par."""
    return int(value + 0.5)


def count(audiences: Iterable[schemas.Audience]) -> dict[schemas.Audience, int]:
    """Câte telefoane sunt din fiecare public; primește publicul fiecărui telefon."""
    counts: dict[schemas.Audience, int] = {"ticket": 0, "promenade": 0}
    for audience in audiences:
        counts[audience] += 1
    return counts


def small_count(number: int) -> schemas.Count:
    """Un număr de telefoane, cu aceeași regulă ca o estimare."""
    if is_hidden(number):
        return schemas.Count(hidden=True)
    return schemas.Count(hidden=False, value=number)


def estimate(devices: Mapping[schemas.Audience, int], factors: Factors) -> schemas.Estimate:
    total = sum(devices.values())
    if is_hidden(total):
        return schemas.Estimate(hidden=True)
    people = sum(number * factors[audience] for audience, number in devices.items())
    return schemas.Estimate(hidden=False, people=rounded(people), devices=total)


def breakdown(
    devices: Mapping[schemas.Audience, int], factors: Factors
) -> schemas.AudienceBreakdown:
    parts = {audience: estimate({audience: devices[audience]}, factors) for audience in devices}
    if any(part.hidden for part in parts.values()):
        # Partea rămasă s-ar afla din total prin scădere.
        parts = {audience: schemas.Estimate(hidden=True) for audience in parts}
    return schemas.AudienceBreakdown(total=estimate(devices, factors), **parts)
