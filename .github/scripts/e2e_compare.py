"""Cifrele API-ului după o seară „Seară mică” publicată live, față de cifrele așteptate.

Folosit de `e2e-smoke.sh`; doar biblioteca standard. Regulile de comparație sunt cele din
`backend/tests/test_golden_evening.py` (celulele R3, R5, R7, R8 și diferențele cunoscute din
`KNOWN`), nu altele: o diferență față de `seara-mica-expected.json` este o constatare, nu ceva de
slăbit aici.

    python3 e2e_compare.py check --url URL --pass contract|exact --expected F --delivered F --out F
    python3 e2e_compare.py summary REZULTAT...
    python3 e2e_compare.py selftest

Tokenul vine doar din variabila de mediu `SMOKE_TOKEN`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

EVENT = "beach-please-2025"
PATH = f"/v1/events/{EVENT}"
PERIMETER = "perimetru"
EVENING = "2025-07-12"
SMALL = range(1, 10)
SCOPES = ("all", "ticket", "promenade")
PARTNER = {"ticket": "promenade", "promenade": "ticket"}
DIRECTIONS = ("in", "out")
COUNTED = ("total", "total_in", "total_out", "last_5m")

# Ca `KNOWN` din test_golden_evening.py, pe (trecere, celulă): ce răspunde backend-ul acum.
# Celula trece dacă backend-ul dă exact această valoare sau cifra așteptată; orice altceva pică.
KNOWN = {
    ("exact", "arrivals 2025-07-12T15:00:00Z ticket"): (
        "#292",
        {"hidden": False, "people": 25, "devices": 9},
    ),
    **{
        (threshold, f"sensors senzor-poarta-{gate} out"): ("#293", answered)
        for threshold in ("contract", "exact")
        for gate, answered in (("arena", 1027), ("est", 298), ("vest", 399))
    },
}

GROUPS = {
    "occupancy": "ocupare la 19:00 … 06:30",
    "dwell": "timp petrecut pe zonă",
    "arrivals": "sosiri pe 15 minute",
    "split": "bilet / promenadă",
    "sensors": "totaluri senzori",
    "delivery": "livrare simulator",
    "read": "citiri (as_of, evening, simulated)",
}


class Unreachable(Exception):
    pass


def same(got, want) -> list[str]:
    if got == want:
        return []
    if isinstance(got, dict) and isinstance(want, dict) and got.keys() == want.keys():
        # Doar cheile care diferă, ca celula să se citească dintr-o privire.
        return [
            "; ".join(
                f"{key}: așteptat {want[key]!r}, primit {got[key]!r}"
                for key in want
                if got[key] != want[key]
            )
        ]
    return [f"așteptat {want!r}, primit {got!r}"]


def estimate(shown, want: int, threshold: str, partner: int | None = None):
    """Ca `_estimate` din test: 1–9 telefoane se ascund cu pragul din contract, iar o parte
    `ticket`/`promenade` se ascunde și când cealaltă are 1–9."""
    if shown is None:
        return None, [f"lipsește (așteptat {want})"]
    if threshold == "contract" and (want in SMALL or partner in SMALL):
        return shown, same(shown, {"hidden": True})
    problems = same(
        {key: shown.get(key) for key in ("hidden", "devices")}, {"hidden": False, "devices": want}
    )
    people = shown.get("people")
    if type(people) is not int or people < 0:
        problems.append(f"`people` trebuie să fie un întreg >= 0 lângă `devices`: {shown!r}")
    return shown, problems


def breakdown(name: str, shown, want: dict, threshold: str) -> dict:
    shown = shown or {}
    cells = {f"{name} total": estimate(shown.get("total"), want["total"], threshold)}
    for audience in PARTNER:
        cells[f"{name} {audience}"] = estimate(
            shown.get(audience), want[audience], threshold, want[PARTNER[audience]]
        )
    return cells


def occupancy_cells(responses: dict, expected: dict, threshold: str) -> dict:
    """R5 și R6 „după seară”: la fiecare moment din `phones`, cu toată seara în bază și ceasul
    mutat la moment, perimetrul din `inside`. Ca în test, se compară cu `phones` (cifrele de
    după toată seara), nu cu `phone_devices` ale motorului, care sunt pentru rejucarea live."""
    cells = {}
    for label, moment in expected["phones"].items():
        response = responses[label]
        zones = moment["zones"]
        shown = {zone["zone_id"]: zone["people"] for zone in response["zones"]}
        listed = sorted(shown)
        cells[f"occupancy {label} zones"] = (listed, same(listed, sorted(set(zones) - {PERIMETER})))
        for zone, want in zones.items():
            people = response["inside"] if zone == PERIMETER else shown.get(zone)
            cells.update(breakdown(f"occupancy {label} {zone}", people, want, threshold))
    return cells


def dwell_one(shown, want: dict, threshold: str, partner: int | None):
    if shown is None:
        return None, [f"lipsește (așteptat {want})"]
    keys = ("hidden", "visits", "devices", "avg_seconds", "median_seconds")
    got = {key: shown[key] for key in keys if key in shown}
    if threshold == "contract" and (want["devices"] in SMALL or partner in SMALL):
        return got, same(got, {"hidden": True})
    return got, same(got, {"hidden": False, **want})


def dwell_cells(responses: dict, expected: dict, threshold: str) -> dict:
    cells = {}
    want_all = expected["dwell"]
    zones = sorted(set(want_all) - {PERIMETER})
    for scope in SCOPES:
        response = responses[scope]
        shown = {zone["zone_id"]: zone for zone in response["zones"]}
        cells[f"dwell {scope} zones"] = (sorted(shown), same(sorted(shown), zones))
        cells[f"dwell {scope} audience"] = (response["audience"], same(response["audience"], scope))
        for zone in zones:
            partner = want_all[zone][PARTNER[scope]]["devices"] if scope in PARTNER else None
            cells[f"dwell {zone} {scope}"] = dwell_one(
                shown.get(zone), want_all[zone][scope], threshold, partner
            )
    return cells


def split_cells(response: dict, expected: dict, threshold: str) -> dict:
    want = expected["visitor_split"]
    series = response["series"]
    ends = [point["ends_at"] for point in series]
    cells = {
        "split intervals": (len(ends), same(ends, [point["ends_at"] for point in want])),
        **breakdown("split now", response["now"], expected["phones"]["06:30"]["zones"][PERIMETER], threshold),
    }
    for index, point in enumerate(want):
        shown = series[index]["people"] if index < len(series) else None
        cells.update(breakdown(f"split {point['ends_at']}", shown, point, threshold))
    return cells


def arrivals_cells(response: dict, expected: dict, threshold: str) -> dict:
    want = expected["arrivals"]["intervals"]
    points = response["intervals"]
    starts = [point["starts_at"] for point in points]
    cells = {
        "arrivals intervals": (len(starts), same(starts, [point["starts_at"] for point in want])),
        "arrivals interval_minutes": (
            response["interval_minutes"],
            same(response["interval_minutes"], expected["arrivals"]["interval_minutes"]),
        ),
    }
    for index, point in enumerate(want):
        shown = points[index].get("actual") if index < len(points) else None
        cells[f"arrivals {point['starts_at']} ticket"] = estimate(shown, point["ticket"], threshold)
    return cells


def sensor_cells(response: dict, expected: dict, threshold: str) -> dict:
    want = expected["sensors"]
    shown = {sensor["sensor_id"]: sensor for sensor in response["sensors"]}
    counted = sorted(s for s, sensor in shown.items() if any(key in sensor for key in COUNTED))
    missing = sorted(set(want) - set(shown))
    cells = {
        "sensors listed": (missing, same(missing, [])),
        "sensors with counts": (counted, same(counted, sorted(want))),
    }
    for sensor_id in sorted(set(shown) - set(want)):
        unfed = {key: shown[sensor_id][key] for key in COUNTED if key in shown[sensor_id]}
        cells[f"sensors {sensor_id} unfed"] = (unfed, same(unfed, {}))
    for sensor_id, counts in want.items():
        for direction in DIRECTIONS:
            got = shown.get(sensor_id, {}).get(f"total_{direction}")
            cells[f"sensors {sensor_id} {direction}"] = (got, same(got, counts[direction]))
    return cells


def delivery_cells(delivered: dict, expected: dict) -> dict:
    """Ce a trimis simulatorul și API-ul a confirmat, față de fluxul de aur. Fereastra citirilor
    de senzori depinde de viteză; la 3600× este de 300 s, ca în fluxul de aur, deci și numărul
    citirilor este fix."""
    stream = expected["stream"]
    pairs = {
        "delivery devices": (delivered.get("sent_devices"), stream["devices"]),
        "delivery events": (delivered.get("sent_events"), sum(stream["events"].values())),
        "delivery readings": (delivered.get("sent_readings"), stream["readings"]),
        "delivery rejected": (delivered.get("rejected"), 0),
        "delivery queued": (delivered.get("queued"), 0),
    }
    return {name: (got, same(got, want)) for name, (got, want) in pairs.items()}


class Api:
    def __init__(self, url: str, token: str) -> None:
        self.url = url.rstrip("/")
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self.token}"}
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            raise Unreachable(f"{method} {path}: HTTP {error.code} {error.read()[:300]!r}") from error
        except OSError as error:
            raise Unreachable(f"{method} {path}: {error}") from error

    def get(self, figure: str, **params: str) -> dict:
        query = "&".join(f"{key}={value}" for key, value in params.items())
        return self.call("GET", f"{PATH}/{figure}" + (f"?{query}" if query else ""))


def read_cells(responses: list[tuple[str, dict, bool, str]]) -> dict:
    """R3 și R9: fiecare citire este la ora ceasului, pentru seara cerută, marcată simulată."""
    cells = {}
    for name, response, with_evening, at in responses:
        cells[f"read {name} as_of"] = (response.get("as_of"), same(response.get("as_of"), at))
        if with_evening:
            got = response.get("evening")
            cells[f"read {name} evening"] = (got, same(got, EVENING))
        cells[f"read {name} simulated"] = (response.get("simulated"), same(response.get("simulated"), True))
    return cells


def classify(threshold: str, name: str, shown, problems: list[str]) -> tuple[str, str]:
    """`ok`, `known` (diferența deschisă, backend-ul dă exact cifra cunoscută) sau `differ`."""
    if not problems:
        return "ok", ""
    known = KNOWN.get((threshold, name))
    if known is not None and shown == known[1]:
        return "known", f"CUNOSCUT {known[0]}: {name}: {problems[0]}"
    return "differ", f"{name}: {'; '.join(problems)}"


def check(args) -> int:
    expected = json.loads(open(args.expected, encoding="utf-8").read())
    delivered = json.loads(open(args.delivered, encoding="utf-8").read()) if args.delivered else None
    api = Api(args.url, os.environ.get("SMOKE_TOKEN", ""))
    threshold = args.threshold
    as_of = expected["as_of"]
    try:
        clock = api.call("GET", "/v1/clock")
        print(f"  ceasul API-ului înainte de citiri: now={clock.get('now')} running={clock.get('running')}")
        # Ca `Api.stop_clock` din test: ceasul oprit la fiecare moment, cu toată seara în bază;
        # ultimul moment este sfârșitul fluxului (06:30), unde ceasul rămâne.
        occupancy = {}
        for label, moment in sorted(expected["phones"].items(), key=lambda item: item[1]["at"]):
            api.call("PUT", "/v1/simulation/clock", {"now": moment["at"], "speed": 1, "running": False})
            occupancy[label] = api.get("occupancy")
        api.call("PUT", "/v1/simulation/clock", {"now": as_of, "speed": 1, "running": False})
        dwell = {scope: api.get("dwell", audience=scope, evening=EVENING) for scope in SCOPES}
        split = api.get("visitor-split", evening=EVENING)
        arrivals = api.get("arrivals", evening=EVENING)
        sensors = api.get("sensors", evening=EVENING)
    except Unreachable as error:
        print(f"EROARE: API-ul nu a răspuns la citiri: {error}", file=sys.stderr)
        return 2
    groups = {
        "occupancy": occupancy_cells(occupancy, expected, threshold),
        "dwell": dwell_cells(dwell, expected, threshold),
        "arrivals": arrivals_cells(arrivals, expected, threshold),
        "split": split_cells(split, expected, threshold),
        "sensors": sensor_cells(sensors, expected, threshold),
        "read": read_cells(
            [
                (f"occupancy {label}", occupancy[label], False, moment["at"])
                for label, moment in expected["phones"].items()
            ]
            + [
                ("visitor-split", split, True, as_of),
                ("arrivals", arrivals, True, as_of),
                ("sensors", sensors, True, as_of),
            ]
            + [(f"dwell {scope}", dwell[scope], True, as_of) for scope in SCOPES],
        ),
    }
    if delivered is not None:
        groups = {"delivery": delivery_cells(delivered, expected), **groups}
    compared = differ = 0
    for group, cells in groups.items():
        lines, known_lines, bad = [], [], 0
        for name, (shown, problems) in cells.items():
            verdict, text = classify(threshold, name, shown, problems)
            if verdict == "differ":
                bad += 1
                lines.append(f"    DIFERĂ {text}")
            elif verdict == "known":
                known_lines.append(f"    {text}")
        compared += len(cells)
        differ += bad
        print(f"  {GROUPS[group]} ({threshold}): {len(cells)} celule, {bad} diferă")
        for line in known_lines + lines:
            print(line)
    with open(args.out, "w", encoding="utf-8") as handle:
        json.dump({"pass": threshold, "compared": compared, "differ": differ}, handle)
    return 0


def summary(paths: list[str]) -> int:
    compared = differ = 0
    for path in paths:
        with open(path, encoding="utf-8") as handle:
            result = json.load(handle)
        compared += result["compared"]
        differ += result["differ"]
    if differ:
        print(f"SMOKE PICAT: {differ} diferențe")
        return 1
    print(f"SMOKE OK: {compared} cifre comparate")
    return 0


def selftest(verbose: bool = False) -> int:
    """Regula celulelor cunoscute și pragul de 10, fără server."""
    failures = []
    cases = 0

    def expect(label: str, got, want) -> None:
        nonlocal cases
        cases += 1
        if verbose:
            print(f"  {label}: {got!r} ({'bine' if got == want else 'GREȘIT'})")
        if got != want:
            failures.append(f"{label}: așteptat {want!r}, primit {got!r}")

    name = "sensors senzor-poarta-arena out"
    for shown, verdict in ((1055, "ok"), (1027, "known"), (1040, "differ"), (None, "differ")):
        expect(f"#293 {shown}", classify("contract", name, shown, same(shown, 1055))[0], verdict)
    name = "arrivals 2025-07-12T15:00:00Z ticket"
    answered = {"hidden": False, "people": 25, "devices": 9}
    third = {"hidden": False, "people": 30, "devices": 10}
    good = {"hidden": False, "people": 3, "devices": 1}
    for shown, verdict in ((good, "ok"), (answered, "known"), (third, "differ")):
        expect(f"#292 {shown}", classify("exact", name, *estimate(shown, 1, "exact"))[0], verdict)
    # Cu pragul din contract, 1 și 9 se ascund la fel: celula se potrivește, fără excepție.
    expect("#292 contract", classify("contract", name, *estimate({"hidden": True}, 1, "contract"))[0], "ok")
    # O celulă necunoscută nu primește niciodată excepția.
    expect("alta", classify("contract", "sensors senzor-poarta-est in", 298, same(298, 277))[0], "differ")
    expect("partener", estimate({"hidden": True}, 40, "contract", partner=3)[1], [])
    expect("10 se arată", estimate({"hidden": True}, 10, "contract")[1] != [], True)
    for line in failures:
        print(f"autotest PICAT: {line}", file=sys.stderr)
    if not failures:
        print(f"autotest comparație: ok, {cases} cazuri")
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="e2e_compare.py")
    commands = parser.add_subparsers(dest="command", required=True)
    one = commands.add_parser("check")
    one.add_argument("--url", required=True)
    one.add_argument("--pass", dest="threshold", choices=("contract", "exact"), required=True)
    one.add_argument("--expected", required=True)
    one.add_argument("--delivered")
    one.add_argument("--out", required=True)
    total = commands.add_parser("summary")
    total.add_argument("results", nargs="+")
    commands.add_parser("selftest").add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    if args.command == "check":
        return check(args)
    if args.command == "summary":
        return summary(args.results)
    return selftest(args.verbose)


if __name__ == "__main__":
    sys.exit(main())
