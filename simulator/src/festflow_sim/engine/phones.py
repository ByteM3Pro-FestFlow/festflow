"""What the phones would report: GPS fixes with error, the app's visit rules, and the
contract events that come out of them.

This is deliberately separate from the truth kept by the engine. A virtual phone sees a
noisy position every `fix_interval` seconds and applies the same rules as the app
(`docs/05-localizare-geofencing.md`):

- a visit to a zone (or to the perimeter) is confirmed after `visit_confirm_s` of
  continuous presence, and is dated at the first fix inside;
- an exit is confirmed by two consecutive fixes outside, and is dated at the first one;
- fixes with a reported accuracy worse than 50 m are ignored;
- inside the perimeter, a location point is sent every 1–2 minutes;
- during a simulated network outage the events wait in the phones' offline queue and
  leave, in order, when the network is back.

All devices are processed together, vectorised, on a fixed grid of simulated time, so
the result does not depend on the playback speed.
"""

from __future__ import annotations

import math

import numpy as np

MAX_ACCURACY_M = 50.0
PERIMETER = -2  # marker used in event helpers


class PhoneMixin:
    def _init_phones(self) -> None:
        self.new_devices: list[int] = []
        self.ph_enter = [0] * self.world.nz
        self.ph_exit = [0] * self.world.nz
        self.per_enter = 0
        self.per_exit = 0
        self.fixes = 0
        self.fixes_ignored = 0

    def _alloc_phones(self, cap: int) -> None:
        f8 = lambda: np.zeros(cap, dtype=np.float64)  # noqa: E731
        self.APP = np.zeros(cap, dtype=bool)
        self.ACC, self.SIG, self.ERRX, self.ERRY = f8(), f8(), f8(), f8()
        self.RX, self.RY = f8(), f8()
        self.HASFIX = np.zeros(cap, dtype=bool)
        self.CONF = np.full(cap, -1, dtype=np.int16)
        self.CAND = np.full(cap, -1, dtype=np.int16)
        self.CAND_T, self.CANDX, self.CANDY = f8(), f8(), f8()
        self.OUTC = np.zeros(cap, dtype=np.uint8)
        self.OUT_T, self.OUTX, self.OUTY = f8(), f8(), f8()
        self.PER_CONF = np.zeros(cap, dtype=bool)
        self.PER_CAND = np.zeros(cap, dtype=bool)
        self.PER_CAND_T, self.PCX, self.PCY = f8(), f8(), f8()
        self.PER_OUTC = np.zeros(cap, dtype=np.uint8)
        self.PER_OUT_T, self.POX, self.POY = f8(), f8(), f8()
        self.NEXT_LOC = f8()
        self.EVN = np.zeros(cap, dtype=np.int32)

    def _register_phone(self, a) -> None:
        i = a.id
        a.device_id = self._uuid()
        self.APP[i] = True
        # Reported accuracy 5–15 m; puppets get the best case so the demo is predictable.
        self.ACC[i] = 5.0 if a.kind == 2 else self.rng.uniform(5.0, 15.0)
        self.SIG[i] = self.ACC[i] / 1.5
        self.new_devices.append(i)

    def device_manifest(self, ids: list[int]) -> list[dict]:
        """Devices in the shape of `POST /v1/simulation/devices`."""
        out = []
        for i in ids:
            a = self.agents[i]
            favs = sorted(a.group.favs, key=lambda k: -self.perfs[k].popularity) if a.group else []
            item = {
                "device_id": a.device_id,
                "has_ticket": bool(a.ticket),
                "favorite_artist_ids": [self.perfs[k].artist_id for k in favs],
            }
            if a.kind == 2:
                item["puppet"] = True
                item["label"] = a.label
            out.append(item)
        return out

    # ------------------------------------------------------------------ fixes

    def _fix_tick(self) -> None:
        n = len(self.agents)
        idx = np.flatnonzero(self.ONMAP[:n] & self.APP[:n])
        if len(idx) == 0:
            return
        t = self.t
        s = self.s
        scale = float(s["gps_noise"])
        k = len(idx)
        x, y = self.positions(idx)

        # Error: a slowly wandering offset (AR(1)), so consecutive fixes are correlated.
        rho = 0.8 ** (float(s["fix_interval"]) / 15.0)
        root = math.sqrt(1.0 - rho * rho)
        sig = self.SIG[idx]
        fresh = ~self.HASFIX[idx]
        noise = self.nprng.standard_normal((2, k))
        ex = np.where(fresh, sig * noise[0], rho * self.ERRX[idx] + root * sig * noise[0])
        ey = np.where(fresh, sig * noise[1], rho * self.ERRY[idx] + root * sig * noise[1])
        self.ERRX[idx], self.ERRY[idx] = ex, ey
        rx, ry = x + scale * ex, y + scale * ey
        self.RX[idx], self.RY[idx] = rx, ry
        self.HASFIX[idx] = True
        self.fixes += k

        usable = self.ACC[idx] * scale <= MAX_ACCURACY_M
        if not usable.all():
            self.fixes_ignored += int(k - usable.sum())
            idx, rx, ry = idx[usable], rx[usable], ry[usable]
            if len(idx) == 0:
                return
        zone = self.world.zones_of(rx, ry)
        inside = self.world.in_perimeter(rx, ry)
        confirm = float(s["visit_confirm_s"])

        # --- perimeter: enter
        pconf = self.PER_CONF[idx]
        began = inside & ~self.PER_CAND[idx]
        j = idx[began]
        self.PER_CAND_T[j], self.PCX[j], self.PCY[j] = t, rx[began], ry[began]
        self.PER_CAND[idx] = inside
        p_enter = inside & ~pconf & (t - self.PER_CAND_T[idx] >= confirm)
        for i in idx[p_enter]:
            self.per_enter += 1
            self._emit_zone(
                i, "zone_enter", PERIMETER, self.PER_CAND_T[i], self.PCX[i], self.PCY[i]
            )
        # --- perimeter: exit (decided here, emitted after the zone exits)
        gone = pconf & ~inside
        pout = np.where(gone, self.PER_OUTC[idx] + 1, 0).astype(np.uint8)
        first = gone & (pout == 1)
        j = idx[first]
        self.PER_OUT_T[j], self.POX[j], self.POY[j] = t, rx[first], ry[first]
        p_exit = gone & (pout >= 2)
        pout[p_exit] = 0
        self.PER_OUTC[idx] = pout
        self.PER_CONF[idx] = (pconf | p_enter) & ~p_exit

        # --- zones: exit
        conf = self.CONF[idx]
        away = (conf >= 0) & (zone != conf)
        outc = np.where(away, self.OUTC[idx] + 1, 0).astype(np.uint8)
        first = away & (outc == 1)
        j = idx[first]
        self.OUT_T[j], self.OUTX[j], self.OUTY[j] = t, rx[first], ry[first]
        z_exit = away & (outc >= 2)
        for i in idx[z_exit]:
            self.ph_exit[self.CONF[i]] += 1
            self._emit_zone(
                i, "zone_exit", int(self.CONF[i]), self.OUT_T[i], self.OUTX[i], self.OUTY[i]
            )
        outc[z_exit] = 0
        conf = np.where(z_exit, -1, conf).astype(np.int16)
        self.OUTC[idx] = outc

        # --- zones: enter
        changed = zone != self.CAND[idx]
        j = idx[changed]
        self.CAND_T[j], self.CANDX[j], self.CANDY[j] = t, rx[changed], ry[changed]
        self.CAND[idx] = zone
        z_enter = (zone >= 0) & (zone != conf) & (conf < 0) & (t - self.CAND_T[idx] >= confirm)
        conf = np.where(z_enter, zone, conf).astype(np.int16)
        self.CONF[idx] = conf
        for i in idx[z_enter]:
            self.ph_enter[self.CONF[i]] += 1
            self._emit_zone(
                i, "zone_enter", int(self.CONF[i]), self.CAND_T[i], self.CANDX[i], self.CANDY[i]
            )

        for i in idx[p_exit]:
            self.per_exit += 1
            self._emit_zone(i, "zone_exit", PERIMETER, self.PER_OUT_T[i], self.POX[i], self.POY[i])

        # --- location points: only from a confirmed stay inside the perimeter, so a
        # phone never reports a position before its perimeter visit exists
        due = inside & self.PER_CONF[idx] & (t >= self.NEXT_LOC[idx])
        sel = idx[due]
        if len(sel):
            # Points go out on the fix grid, so leave room for the wait until the next
            # fix: the gap between two points stays within 1–2 minutes.
            mean = float(s["location_interval"])
            low = mean * 2 / 3
            high = max(low, mean * 4 / 3 - float(s["fix_interval"]))
            self.NEXT_LOC[sel] = t + self.nprng.uniform(low, high, len(sel))
            self.ev_counts["location"] += len(sel)
            self.EVN[sel] += 1
            if self.emit:
                when = self.iso(t)
                agents = self.agents
                lx, ly = rx[due], ry[due]
                sink = self._sink()
                for m, i in enumerate(sel):
                    sink.append(
                        {
                            "id": self._uuid(),
                            "device_id": agents[i].device_id,
                            "type": "location",
                            "occurred_at": when,
                            "time_basis": "event",
                            "position": self._position(i, lx[m], ly[m]),
                        }
                    )

    def _position(self, i: int, x: float, y: float) -> dict:
        lon, lat = self.world.to_lonlat(float(x), float(y))
        accuracy = max(1.0, float(self.ACC[i]) * float(self.s["gps_noise"]))
        return {"lat": round(lat, 7), "lon": round(lon, 7), "accuracy_m": round(accuracy, 1)}

    def _emit_zone(self, i: int, kind: str, zone: int, when: float, x: float, y: float) -> None:
        self.ev_counts[kind] += 1
        self.EVN[i] += 1
        if self.emit:
            zone_id = (
                self.world.map.perimeter_id if zone == PERIMETER else self.world.zones[zone].id
            )
            self._sink().append(
                {
                    "id": self._uuid(),
                    "device_id": self.agents[i].device_id,
                    "type": kind,
                    "occurred_at": self.iso(when),
                    "time_basis": "event",
                    "zone_id": zone_id,
                    "position": self._position(i, x, y),
                }
            )

    def _emit_approach(self, a, distance: int, eta: int, zone_id: str | None = None) -> None:
        """A distance ring crossed, or an approach zone entered (`zone_id`): the key is
        there only inside a zone, and no position ever leaves the phone out here."""
        self.ev_counts["approach"] += 1
        self.EVN[a.id] += 1
        if zone_id is not None:
            self.approach_zone_phones[zone_id] = self.approach_zone_phones.get(zone_id, 0) + 1
        if self.emit:
            event = {
                "id": self._uuid(),
                "device_id": a.device_id,
                "type": "approach",
                "occurred_at": self.iso(),
                "time_basis": "event",
                "distance_m": int(distance),
                "eta_seconds": int(eta),
            }
            if zone_id is not None:
                event["approach_zone_id"] = zone_id
            self._sink().append(event)

    def _phone_depart(self, a) -> None:
        """The phone left the site: close whatever visit it still had open."""
        i = a.id
        x, y = (self.RX[i], self.RY[i]) if self.HASFIX[i] else self.pos(a)
        if self.CONF[i] >= 0:
            self.ph_exit[self.CONF[i]] += 1
            self._emit_zone(i, "zone_exit", int(self.CONF[i]), self.t, x, y)
        if self.PER_CONF[i]:
            self.per_exit += 1
            self._emit_zone(i, "zone_exit", PERIMETER, self.t, x, y)
        self.CONF[i] = self.CAND[i] = -1
        self.OUTC[i] = self.PER_OUTC[i] = 0
        self.PER_CONF[i] = self.PER_CAND[i] = False
        self.HASFIX[i] = False
