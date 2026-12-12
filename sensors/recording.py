"""Înregistrarea și reluarea a ce văd senzorii (--record, --replay).

Un fișier JSONL (comprimat dacă se termină în .gz). Prima linie e antetul, apoi
câte o linie pe citire, cu secundele de la început pe ceasul monoton:

    {"v": 1, "mode": "gate", "cfg": {...}, "laser": true, "started": "2026-12-12T11:00:00Z",
     "note": "...", "truth": {"in": 25, "out": 25}, "expect": {"in": 24, "out": 25, "unknown": 1}}
    {"t": 0.051, "r": [[x, y, s], ...]}      cadru radar: mm, mm, cm/s
    {"t": 0.060, "l": 812}                   laser, mm (9999 = nimic în rază)
    {"t": 12.5, "cfg": {...}}                reglaje schimbate din aplicație

`truth` e ce s-a numărat de mână la poartă; `expect` e ce dă logica atunci când
înregistrarea a fost acceptată. Testele de aur cer ca reluarea să dea exact `expect`.
"""
from __future__ import annotations

import gzip
import json
import threading
import time
from pathlib import Path

import drivers

TICK_S = 0.05          # ca firul `ticker` din festflow_sensor.py
DRAIN_S = 2.0          # după ultima citire, cât lăsăm logica să încheie trecerile începute
COUNT_KEYS = {"gate": ("in", "out", "unknown", "total"), "bar": ("served", "q")}


def _open(path: Path, mode: str):
    path = Path(path)
    if path.suffix == ".gz":
        return gzip.open(path, mode + "t", encoding="utf-8")
    return open(path, mode, encoding="utf-8", buffering=1 if mode == "w" else -1)


class Recorder:
    def __init__(self, path, cfg: dict, laser: bool, clock=time.monotonic, note: str = ""):
        self.now = clock
        self.start = clock()
        self.lock = threading.Lock()
        self.file = _open(path, "w")
        self._write({"v": 1, "mode": cfg["mode"], "cfg": dict(cfg), "laser": laser,
                     "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "note": note})

    def _t(self) -> float:
        return round(self.now() - self.start, 3)

    def _write(self, line: dict) -> None:
        with self.lock:
            if self.file:
                self.file.write(json.dumps(line, separators=(",", ":"), ensure_ascii=False) + "\n")

    def radar(self, targets: list[dict]) -> None:
        self._write({"t": self._t(), "r": [[t["x"], t["y"], t["s"]] for t in targets]})

    def laser(self, mm: int) -> None:
        self._write({"t": self._t(), "l": int(mm)})

    def cfg(self, cfg: dict) -> None:
        self._write({"t": self._t(), "cfg": dict(cfg)})

    def close(self) -> None:
        with self.lock:
            if self.file:
                self.file.close()
                self.file = None


def read(path) -> tuple[dict, list[dict]]:
    lines = []
    try:
        with _open(path, "r") as f:
            for line in f:
                if line.strip():
                    try:
                        lines.append(json.loads(line))
                    except json.JSONDecodeError:
                        break                  # ultima linie, tăiată la oprire
    except EOFError:
        pass                                   # .gz neînchis (Pi scos din priză): rămâne ce s-a scris
    return lines[0], lines[1:]


def counts(snapshot: dict) -> dict:
    """Cifrele care contează din răspunsul /data, pentru modul activ."""
    mode = snapshot["cfg"]["mode"]
    return {k: snapshot[mode][k] for k in COUNT_KEYS[mode]}


def replay(path, make_unit) -> tuple[dict, dict]:
    """Trece înregistrarea prin aceeași logică, pe un ceas simulat, cât de repede se poate.

    `make_unit(cfg, clock)` face unitatea (festflow_sensor.Unit). Dă antetul și ce
    ar fi arătat /data la sfârșit."""
    header, events = read(path)
    now = [0.0]
    quiet, drivers.QUIET = drivers.QUIET, True
    unit = make_unit(dict(header["cfg"]), clock=lambda: now[0])
    if header.get("laser"):
        unit.set_laser_present()
    next_tick = 0.0

    def run_until(t):
        nonlocal next_tick
        while next_tick <= t:
            now[0] = next_tick
            unit.tick()
            next_tick = round(next_tick + TICK_S, 6)

    for ev in events:
        run_until(ev["t"])
        now[0] = ev["t"]
        if "r" in ev:
            unit.on_radar([{"x": x, "y": y, "s": s} for x, y, s in ev["r"]])
        elif "l" in ev:
            unit.on_laser(ev["l"])
        elif "cfg" in ev:
            unit.set_cfg(ev["cfg"])
    run_until(now[0] + DRAIN_S)
    drivers.QUIET = quiet
    return header, unit.snapshot()


def rewrite_header(path, header: dict) -> None:
    """Scrie antetul nou (de exemplu `expect` acceptat), cu citirile neschimbate."""
    _, events = read(path)
    with _open(path, "w") as f:
        for line in [header, *events]:
            f.write(json.dumps(line, separators=(",", ":"), ensure_ascii=False) + "\n")


def describe(path, header: dict, events: list[dict], got: dict) -> str:
    radar = sum(1 for e in events if "r" in e)
    laser = sum(1 for e in events if "l" in e)
    seconds = events[-1]["t"] if events else 0
    out = [f"Recording: {path}  ({header['mode']} mode, {seconds:.0f} s, {radar} radar frames, {laser} laser readings)",
           "Counted now:     " + ", ".join(f"{k} {v}" for k, v in got.items())]
    if "expect" in header:
        same = all(got.get(k) == v for k, v in header["expect"].items())
        out.append("Accepted before: " + ", ".join(f"{k} {v}" for k, v in header["expect"].items())
                   + ("  (same)" if same else "  (DIFFERENT)"))
    truth = header.get("truth")
    if truth:
        real = sum(truth.values())
        counted = sum(got.get(k, 0) for k in truth) + (got.get("unknown", 0) if "unknown" not in truth else 0)
        error = abs(counted - real) / real * 100 if real else 0.0
        out.append("Counted by hand: " + ", ".join(f"{k} {v}" for k, v in truth.items())
                   + f"  -> total error {error:.1f}%")
    return "\n".join(out)
