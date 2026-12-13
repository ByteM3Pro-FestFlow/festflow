"""Everything the control room reads: frames, status, inspection, series, and the
consistency checks that compare the engine's ledgers with each other and with geometry."""

from __future__ import annotations

import struct
from collections import deque

import numpy as np
from shapely.geometry import Point as ShPoint

# Mirrors of the constants in core.py (importing them would be circular).
QUEUE, WALK, DWELL, LINGER, LEAVE, GONE = 1, 2, 3, 4, 5, 6
VISITOR, STAFF, PUPPET = 0, 1, 2
F_MISMATCH, F_MANUAL = 16, 32
NO_ZONE = 255
STATE_LABELS = {
    0: "pe drum",
    1: "la coadă",
    2: "merge",
    3: "stă în zonă",
    4: "zăbovește pe promenadă",
    5: "pleacă",
    6: "a plecat",
}
STATE_KEYS = {1: "queued", 2: "walking", 3: "dwelling", 4: "lingering", 5: "leaving"}
SAMPLE = 12
# The categories of points of interest, in the order the page lists them.
POI_LABELS = (
    ("toilet", "Toalete"),
    ("food", "Mâncare"),
    ("drink", "Băuturi"),
    ("shop", "Magazine"),
    ("activation", "Activări parteneri"),
    ("attraction", "Atracții"),
    ("service", "Servicii"),
    ("medical", "Medical"),
)


class ObserveMixin:
    def _init_observe(self) -> None:
        self.INS = np.zeros(self.cap, dtype=bool)  # visitors inside the site
        self.MAN = np.zeros(self.cap, dtype=bool)
        self.sensor_sent = [{"in": 0, "out": 0} for _ in self.world.gates]
        self.series_data: dict[str, list] = {}
        self._cum: deque = deque(maxlen=6)
        self._last_minute = (0, 0)
        self._consistency = {"ok": True, "checked_t": 0.0, "checks": []}
        self._failed_checks: set[str] = set()

    # ------------------------------------------------------------------ helpers

    def _n(self) -> int:
        return len(self.agents)

    def _inside_visitors(self) -> np.ndarray:
        return np.flatnonzero(self.INS[: self._n()])

    def _cumulative(self) -> dict:
        return {
            "arrivals": self.arrivals,
            "departed": self.departed,
            "zone_in": list(self.zone_in),
            "zone_out": list(self.zone_out),
            "gate_in": [g.in_total for g in self.gates],
            "gate_out": [g.out_total for g in self.gates],
        }

    def _delta5(self) -> dict:
        now = self._cumulative()
        if not self._cum:
            return now
        old = self._cum[0]
        out = {}
        for key, value in now.items():
            if isinstance(value, list):
                out[key] = [a - b for a, b in zip(value, old[key], strict=True)]
            else:
                out[key] = value - old[key]
        return out

    def _phone_counts(self):
        """Per zone: devices truly there, devices whose phone confirmed a visit there,
        and confirmed ones that are not there. Puppets are phones too, so they count
        here, though not among the people."""
        n = self._n()
        nz = self.world.nz
        dev = np.flatnonzero(self.APP[:n])
        zone = self.ZONE[dev].astype(np.int16)
        zone[zone == NO_ZONE] = -1
        conf = self.CONF[dev]
        present = self.INS[dev] | ((self.KIND[dev] == PUPPET) & self.ONMAP[dev])
        true = np.bincount(zone[present & (zone >= 0)], minlength=nz)
        phone = np.bincount(conf[conf >= 0], minlength=nz)
        false = np.bincount(conf[(conf >= 0) & (conf != zone)], minlength=nz)
        return true, phone, false, int(self.INS[dev].sum())

    def _record_minute(self) -> None:
        data = self.series_data
        n = self._n()
        ins = self.INS[:n]
        ticket = int((ins & ((self.FLAGS[:n] & 1) > 0)).sum())
        _, phone, _, _ = self._phone_counts()
        row = {
            "inside": self.inside,
            "ticket_inside": ticket,
            "promenade_inside": self.inside - ticket,
            "arrivals": self.arrivals - self._last_minute[0],
            "departures": self.departed - self._last_minute[1],
            "queued": self.queued,
            "approaching": self.approaching,
        }
        for zi, zone in enumerate(self.world.zones):
            row[f"zone:{zone.id}"] = self.zone_people[zi]
            row[f"phone:{zone.id}"] = int(phone[zi])
        for g in self.gates:
            row[f"gate_in:{g.info.id}"] = g.in_total
            row[f"gate_out:{g.info.id}"] = g.out_total
            row[f"queue:{g.info.id}"] = len(g.queue)
        score = self.dispatch_score
        row["coverage"] = round(score["coverage"], 3)
        row["needs_open"] = score["needs_open"]
        row["staff_shortfall"] = score["shortfall"]
        row["gate_diverted_person_minutes"] = round(score["gate_diverted_person_minutes"], 1)
        row["stand_queue"] = int(self.q_len.sum())
        row["stand_wait_max"] = int(self._stand_wait_s().max()) if len(self.stands) else 0
        for key, value in row.items():
            data.setdefault(key, []).append(value)
        self._last_minute = (self.arrivals, self.departed)
        self._cum.append(self._cumulative())

    # ------------------------------------------------------------------ frame

    def frame(self, reported: bool = False) -> bytes:
        n = self._n()
        idx = np.flatnonzero(self.ONMAP[:n])
        k = len(idx)
        x, y = self.positions(idx)
        xy = np.empty(2 * k, dtype="<i2")
        xy[0::2] = np.clip(np.rint(x * 10), -32767, 32767)
        xy[1::2] = np.clip(np.rint(y * 10), -32767, 32767)
        attr = np.empty(4 * k, dtype=np.uint8)
        flags = self.FLAGS[idx].copy()
        conf = self.CONF[idx]
        zone = self.ZONE[idx]
        mismatch = self.APP[idx] & (np.where(conf < 0, NO_ZONE, conf) != zone)
        flags[mismatch] |= F_MISMATCH
        flags[self.MAN[idx]] |= F_MANUAL
        attr[0::4], attr[1::4], attr[2::4], attr[3::4] = (
            flags,
            self.STATE[idx],
            zone,
            self.DEST[idx],
        )
        parts = [
            struct.pack("<BBHId", 1, 1, 1 if reported else 0, k, self.t),
            idx.astype("<u4").tobytes(),
            xy.tobytes(),
            attr.tobytes(),
        ]
        if reported:
            rxy = np.empty(2 * k, dtype="<i2")
            has = self.APP[idx] & self.HASFIX[idx]
            rxy[0::2] = np.where(has, np.clip(np.rint(self.RX[idx] * 10), -32767, 32767), -32768)
            rxy[1::2] = np.where(has, np.clip(np.rint(self.RY[idx] * 10), -32767, 32767), 0)
            parts.append(rxy.tobytes())
        return b"".join(parts)

    # ------------------------------------------------------------------ status

    def _zone_rows(self) -> list[dict]:
        true, phone, false, dev_inside = self._phone_counts()
        share = dev_inside / self.inside if self.inside else float(self.s["app_share"])
        delta = self._delta5()
        rows = []
        for zi, zone in enumerate(self.world.zones):
            rows.append(
                {
                    "id": zone.id,
                    "people": self.zone_people[zi],
                    "devices": int(true[zi]),
                    "phone_devices": int(phone[zi]),
                    "estimate": int(round(phone[zi] / share)) if share > 0 else 0,
                    "capacity": self.zone_capacity[zi],
                    "closed": self.zone_closed[zi],
                    "pull": self.zone_pull[zi],
                    "in_5m": delta["zone_in"][zi],
                    "out_5m": delta["zone_out"][zi],
                    "avg_dwell_s": (
                        round(self.dwell_sum[zi] / self.dwell_n[zi]) if self.dwell_n[zi] else 0
                    ),
                    "phone_false": int(false[zi]),
                }
            )
        return rows

    def _gate_rows(self) -> list[dict]:
        delta = self._delta5()
        rows = []
        for i, g in enumerate(self.gates):
            rate = self._rate_per_min(g)
            rows.append(
                {
                    "id": g.info.id,
                    "open": g.open,
                    "queue": len(g.queue),
                    "lanes": g.lanes + g.staff,
                    "base_lanes": g.lanes,
                    "staff": g.staff,
                    "rate_per_min": round(rate, 1),
                    "in_total": g.in_total,
                    "out_total": g.out_total,
                    "in_5m": delta["gate_in"][i],
                    "out_5m": delta["gate_out"][i],
                    "wait_s": round(self._gate_wait_s(g)),  # closed: counts the time closed
                }
            )
        return rows

    def _path_rows(self) -> list[dict]:
        w = self.world
        return [
            {
                "id": w.edges[e].id,
                "n": self.edge_n[e],
                "density": round(self.edge_n[e] / (w.edge_len[e] * w.edge_width[e]), 3),
                "speed_factor": round(self._edge_factor(e), 2),
                "closed": self.edge_closed[e],
            }
            for e in range(w.ne)
        ]

    def _perf(self, p) -> dict:
        return {
            "performance_id": p.performance_id,
            "name": p.name,
            "start_t": p.start_t,
            "end_t": p.end_t,
        }

    def status(self) -> dict:
        n = self._n()
        ins_idx = self._inside_visitors()
        states = np.bincount(self.STATE[ins_idx], minlength=7)
        ticket = int(((self.FLAGS[ins_idx] & 1) > 0).sum())
        devices_inside = int(self.APP[ins_idx].sum())
        onmap = self.ONMAP[:n]
        kind = self.KIND[:n]
        delta = self._delta5()
        in_zones = sum(self.zone_people)
        playing = next((p for p in self.perfs if p.start_t <= self.t < p.end_t), None)
        upcoming = next((p for p in self.perfs if p.start_t > self.t), None)
        return {
            "type": "status",
            "t": round(self.t, 2),
            "mode": self.mode,
            "totals": {
                "people": self.n_people,
                "approaching": self.approaching,
                "queued": self.queued,
                "inside": self.inside,
                "departed": self.departed,
                "no_show": self.no_show,
                "ticket_inside": ticket,
                "promenade_inside": self.inside - ticket,
                "devices_inside": devices_inside,
                "staff": int((onmap & (kind == STAFF)).sum()),
                "puppets": int((onmap & (kind == PUPPET)).sum()),
                "walking": int(states[WALK]),
                "in_zones": in_zones,
                "lingering": int(states[LINGER]),
                "leaving": int(states[LEAVE]),
                "arrivals_5m": delta["arrivals"],
                "departures_5m": delta["departed"],
                "held": sum(len(g.members) for g in self.held),
            },
            "zones": self._zone_rows(),
            "promenade": {
                "people": self.inside - in_zones,
                "devices": int((self.APP[ins_idx] & (self.ZONE[ins_idx] == NO_ZONE)).sum()),
            },
            "gates": self._gate_rows(),
            "paths": self._path_rows(),
            "now_playing": self._perf(playing) if playing else None,
            "next_up": self._perf(upcoming) if upcoming else None,
            "incidents": list(self.incidents.values()),
            "events": dict(self.ev_counts),
            "phones": {
                "fixes": self.fixes,
                "fixes_ignored": self.fixes_ignored,
                "devices": int(self.APP[:n].sum()),
                "offline_queued": len(self.offline_queue),
            },
            "staffing": self.staffing_status(),
            "challenges": self.challenges_status(),
            "sensors": self.queues_status(),
            "consistency": self.check_consistency(),
        }

    # ------------------------------------------------------------------ consistency

    def check_consistency(self) -> dict:
        """Compare every ledger with an independent count. Any failure is a bug."""
        w = self.world
        n = self._n()
        checks: list[dict] = []

        def add(check_id, label, ok, detail, severity="error"):
            checks.append(
                {
                    "id": check_id,
                    "label": label,
                    "ok": bool(ok),
                    "detail": detail,
                    "severity": severity,
                }
            )

        total = self.approaching + self.queued + self.inside + self.departed + self.no_show
        add(
            "conservation",
            "Oameni: toți sunt undeva",
            total == self.n_people,
            f"{self.n_people} = {self.approaching} pe drum + {self.queued} la coadă + "
            f"{self.inside} înăuntru + {self.departed} plecați + {self.no_show} nu au venit",
        )

        sites = [self.gates[i] for i in w.site_gates]
        gate_in = sum(g.in_total for g in sites)
        gate_out = sum(g.out_total for g in sites)
        add(
            "gates",
            "Înăuntru = intrări − ieșiri pe la porți",
            self.inside == gate_in - gate_out + self.spawned_inside,
            f"{self.inside} = {gate_in} − {gate_out} + {self.spawned_inside} apăruți direct",
        )

        onmap = self.ONMAP[:n]
        kind = self.KIND[:n]
        ins = self.INS[:n]
        counted = int(ins.sum())
        outside = int((onmap & ~ins & (kind == VISITOR)).sum())
        add(
            "presence",
            "Contoarele globale = oamenii de pe hartă",
            counted == self.inside and outside == self.queued,
            f"înăuntru {counted}/{self.inside}, la intrare {outside}/{self.queued}",
        )

        zone = self.ZONE[:n]
        visitors = np.bincount(zone[ins & (zone != NO_ZONE)], minlength=w.nz)[: w.nz]
        staff = np.bincount(zone[onmap & (kind == STAFF) & (zone != NO_ZONE)], minlength=w.nz)[
            : w.nz
        ]
        bad = [
            w.zones[i].id
            for i in range(w.nz)
            if visitors[i] != self.zone_people[i] or staff[i] != self.zone_staff[i]
        ]
        add(
            "zones",
            "Contoarele zonelor = oamenii din zone",
            not bad,
            "toate zonele se potrivesc" if not bad else "diferă: " + ", ".join(bad),
        )

        edges = np.bincount(self.EDGE[:n][onmap & (self.EDGE[:n] >= 0)], minlength=w.ne)
        bad = [w.edges[e].id for e in range(w.ne) if edges[e] != self.edge_n[e]]
        add(
            "paths",
            "Contoarele aleilor = oamenii de pe alei",
            not bad,
            "toate aleile se potrivesc" if not bad else "diferă: " + ", ".join(bad[:5]),
        )

        idx = np.flatnonzero(onmap & (kind != PUPPET))
        x, y = self.positions(idx)
        geo = w.zones_of(x, y)
        logical = self.ZONE[idx].astype(np.int16)
        logical[logical == NO_ZONE] = -1
        wrong = 0
        example = ""
        for m in np.flatnonzero(geo != logical):
            near = [zi for zi in (int(geo[m]), int(logical[m])) if zi >= 0]
            if all(w.boundary_distance(zi, float(x[m]), float(y[m])) > 0.3 for zi in near):
                wrong += 1
                example = f" (de exemplu #{int(idx[m])})"
        inside_idx = np.flatnonzero(ins)
        px, py = self.positions(inside_idx)
        escaped = int((~w.in_perimeter(px, py)).sum())
        if escaped:
            boundary = w.perimeter_poly.exterior

            out = np.flatnonzero(~w.in_perimeter(px, py))
            escaped = sum(
                1 for m in out if boundary.distance(ShPoint(float(px[m]), float(py[m]))) > 0.3
            )
        add(
            "geometry",
            "Poziția de pe hartă = zona din evidență",
            wrong == 0 and escaped == 0,
            f"{len(idx)} verificați, {wrong} în altă zonă{example}, "
            f"{escaped} în afara perimetrului",
        )

        in_queues = sum(len(g.queue) for g in self.gates)
        queued_state = int((onmap & (self.STATE[:n] == QUEUE)).sum())
        add(
            "queues",
            "Cozile porților = oamenii în așteptare",
            in_queues == queued_state,
            f"{in_queues} în cozi, {queued_state} cu starea «la coadă»",
        )

        bad = [
            g.info.id
            for i, g in enumerate(self.gates)
            if self.sensor_sent[i]["in"] + g.win_in != g.in_total
            or self.sensor_sent[i]["out"] + g.win_out != g.out_total
        ]
        add(
            "sensors",
            "Senzorii au numărat fiecare trecere",
            not bad,
            "citiri trimise + fereastra curentă = treceri"
            if not bad
            else "diferă: " + ", ".join(bad),
        )

        dev = self.APP[:n]
        conf = self.CONF[:n][dev]
        open_now = np.bincount(conf[conf >= 0], minlength=w.nz)
        bad = [
            w.zones[i].id for i in range(w.nz) if self.ph_enter[i] - self.ph_exit[i] != open_now[i]
        ]
        per_open = int(self.PER_CONF[:n][dev].sum())
        add(
            "phone_events",
            "Evenimentele telefoanelor: fiecare intrare are o ieșire",
            not bad and self.per_enter - self.per_exit == per_open,
            f"vizite deschise: {int(open_now.sum())} în zone, {per_open} în perimetru"
            if not bad
            else "diferă: " + ", ".join(bad),
        )

        stuck = np.flatnonzero(onmap & (self.NEXT_T[:n] < self.t - 1.0))
        add(
            "liveness",
            "Nimeni nu a rămas blocat",
            len(stuck) == 0,
            "toți au un pas următor programat"
            if len(stuck) == 0
            else f"{len(stuck)} fără pas următor (de exemplu #{int(stuck[0])})",
        )

        late = self._heap[0][0] if self._heap else self.t
        add(
            "clock",
            "Niciun eveniment rămas în urmă",
            late >= self.t - 1e-6,
            f"următorul eveniment la {late:.1f}, ceasul la {self.t:.1f}",
        )

        ok, detail = self.check_staffing()
        add("staffing", "Evidența personalului = oamenii de la posturi", ok, detail)

        over = [
            f"{w.zones[i].name} ({self.zone_people[i]}/{self.zone_capacity[i]})"
            for i in range(w.nz)
            if self.zone_people[i] > self.zone_capacity[i]
        ]
        add(
            "capacity",
            "Nicio zonă peste capacitate",
            not over,
            "în limite" if not over else ", ".join(over),
            severity="warn",
        )

        queues_ok, queues_detail = self.queues_consistent()
        add(
            "stand_queues",
            "Cozi la standuri: veniți = serviți + au renunțat + la coadă",
            queues_ok,
            queues_detail,
        )

        failed = {c["id"] for c in checks if not c["ok"] and c["severity"] == "error"}
        for check in checks:
            if check["id"] in failed - self._failed_checks:
                self.log("error", "consistency", f"{check['label']}: {check['detail']}")
        self._failed_checks = failed
        self._consistency = {"ok": not failed, "checked_t": round(self.t, 2), "checks": checks}
        return self._consistency

    # ------------------------------------------------------------------ series

    def series(self, keys=None) -> dict:
        data = self.series_data
        if keys:
            data = {k: data[k] for k in keys if k in data}
        return {"type": "series", "step_s": 60, "t0": 60, "keys": list(data), "data": data}

    def _series_slice(self, *keys: str) -> dict:
        out = {"step_s": 60, "t0": 60}
        for name, key in zip(keys[0::2], keys[1::2], strict=True):
            out[name] = self.series_data.get(key, [])
        return out

    # ------------------------------------------------------------------ inspect

    def inspect(self, target: dict) -> dict:
        from .core import CommandError

        if not isinstance(target, dict):
            raise CommandError("țintă lipsă")
        if "agent" in target:
            return self._inspect_agent(self._agent(target["agent"]))
        if "group" in target:
            g = self.groups.get(target["group"]) if isinstance(target["group"], int) else None
            if g is None:
                raise CommandError("grup necunoscut")
            return self._inspect_group(g)
        if "wave" in target:
            wave = self.waves.get(target["wave"]) if isinstance(target["wave"], int) else None
            if wave is None:
                raise CommandError("val necunoscut")
            return self._inspect_wave(wave)
        if "zone" in target:
            return self._inspect_zone(self._zone(target["zone"]))
        if "gate" in target:
            return self._inspect_gate(self._gate(target["gate"]))
        if "path" in target:
            e = (
                self.world.edge_index.get(target["path"])
                if isinstance(target["path"], str)
                else None
            )
            if e is None:
                raise CommandError("alee necunoscută")
            return self._inspect_path(e)
        if "region" in target:
            return self._inspect_region(target["region"])
        raise CommandError("țintă necunoscută")

    def _zone_id(self, zi: int):
        return self.world.zones[zi].id if 0 <= zi < self.world.nz else None

    def _dest_name(self, goal):
        if goal is None:
            return None
        if goal.kind == "zone":
            return self.world.zones[goal.zone].id
        return "exit" if goal.kind == "exit" else "promenade"

    def _favorites(self, g) -> list[dict]:
        if g is None:
            return []
        return [
            {
                "artist_id": self.perfs[k].artist_id,
                "name": self.perfs[k].name,
                "start_t": self.perfs[k].start_t,
                "end_t": self.perfs[k].end_t,
            }
            for k in g.favs
        ]

    def _route_points(self, a) -> list:
        """The rest of the agent's route, as map points."""
        w = self.world
        x, y = self.pos(a)
        points = [[round(x, 1), round(y, 1)]]
        i = a.id
        if self.T1[i] > self.t:
            points.append([round(float(self.BX[i]), 1), round(float(self.BY[i]), 1)])
        for step in a.steps:
            if step[0] == "edge":
                px, py = w.edge_point(step[1], step[3], a.ox, a.oy)
                points.append([round(px, 1), round(py, 1)])
            elif step[0] in ("in", "cross"):
                cx, cy = w.zone_polys[step[1]].centroid.coords[0]
                points.append([round(cx, 1), round(cy, 1)])
            elif step[0] == "out" and a.entry >= 0:
                ex, ey = w.node_xy[a.entry]
                points.append([round(float(ex), 1), round(float(ey), 1)])
        return points

    def _inspect_agent(self, a) -> dict:
        i = a.id
        g = a.group
        x, y = self.pos(a)
        goal = a.manual or a.goal
        reported = None
        error = None
        if a.app and self.HASFIX[i]:
            reported = [round(float(self.RX[i]), 1), round(float(self.RY[i]), 1)]
            error = round(float(np.hypot(self.RX[i] - x, self.RY[i] - y)), 1)
        zone = a.zone
        if a.kind == PUPPET:
            zone = self.world.zone_at(x, y)
        moving = self.T1[i] > self.t
        speed = 0.0
        if moving:
            span = self.T1[i] - self.T0[i]
            speed = float(np.hypot(self.BX[i] - self.AX[i], self.BY[i] - self.AY[i]) / span)
        next_t = float(self.NEXT_T[i])
        data = {
            "kind": "agent",
            "id": i,
            "role": ("visitor", "staff", "puppet")[a.kind],
            "label": a.label,
            "ticket": bool(a.ticket),
            "app": bool(a.app),
            "device_id": a.device_id,
            "group_id": g.id if g else None,
            "group_size": len(g.members) if g else None,
            "wave_id": a.wave,
            "state": a.state,
            "state_label": STATE_LABELS[a.state],
            "zone_id": self._zone_id(zone),
            "dest": self._dest_name(goal),
            "pos": [round(x, 1), round(y, 1)] if a.state not in (0, GONE) else None,
            "reported": reported,
            "gps_error_m": error,
            "accuracy_m": round(float(self.ACC[i] * self.s["gps_noise"]), 1) if a.app else None,
            "speed_mps": round(speed, 2),
            "profile": g.profile if g else None,
            "favorites": self._favorites(g),
            "arrived_t": a.arrived_t,
            "leave_t": g.leave_t if g else None,
            "gone_t": a.gone_t,
            "next_decision_t": None if next_t == float("inf") else round(next_t, 1),
            "activity": goal.text if goal else (a.history[-1][1] if a.history else ""),
            "route": self._route_points(a) if a.state not in (0, GONE) else [],
            "visits": [
                {"zone_id": self._zone_id(v[0]), "enter_t": v[1], "exit_t": v[2]}
                for v in a.visits[-30:]
            ],
            "history": [{"t": round(t, 1), "text": text} for t, text in a.history[-40:]],
            "manual": a.manual is not None,
            "external": bool(a.external),
            "autowalk": None,
        }
        walk = self.autowalk_info(a)
        if walk is not None:  # a real phone: what its own walk is doing
            data["autowalk"] = walk
            data["favorites"] = walk["favorites"]
            if walk["on"]:
                data["activity"] = walk["activity"] or data["activity"]
                data["dest"] = self._dest_name(self.autowalks[a.id].goal)
        if a.kind == STAFF:
            data["staff_role"] = a.role
            data["at_post"] = a.at_post
            post = a.post
            data["post"] = (
                None
                if post is None
                else self.gates[post[1]].info.id
                if post[0] == "gate"
                else self.world.zones[post[1]].id
                if post[0] == "zone"
                else "promenade"
            )
            data["staff_state"] = self._staff_state(a)
            data["pinned"] = a.pinned
            data["need_id"] = a.need
            data["challenge_id"] = a.challenge
            data["home"] = self._post_view(a.home)
            data["eta_s"] = self._staff_eta(a)
            data["shift"] = {
                "posts": [{"t": round(t, 1), "text": text} for t, text in a.shift[-30:]]
            }
        if a.app:
            data["phone"] = {
                "zone_id": self._zone_id(int(self.CONF[i])),
                "candidate_zone_id": self._zone_id(int(self.CAND[i])),
                "candidate_since_t": float(self.CAND_T[i]) if self.CAND[i] >= 0 else None,
                "in_perimeter": bool(self.PER_CONF[i]),
                "events_sent": int(self.EVN[i]),
            }
        if g is not None and a.state == 0:
            data["arrive_t"] = g.arrive_t
            data["gate_id"] = self.gates[g.gate].info.id
        return data

    def _inspect_group(self, g) -> dict:
        live = [a for a in g.members if self.ONMAP[a.id]]
        centroid, spread = None, None
        if live:
            pts = np.array([self.pos(a) for a in live])
            c = pts.mean(axis=0)
            centroid = [round(float(c[0]), 1), round(float(c[1]), 1)]
            spread = round(float(np.hypot(*(pts - c).T).max()), 1)
        return {
            "kind": "group",
            "id": g.id,
            "size": len(g.members),
            "ticket": g.ticket,
            "members": [a.id for a in g.members],
            "on_map": len(live),
            "activity": g.goal.text if g.goal else "",
            "dest": self._dest_name(g.goal),
            "favorites": self._favorites(g),
            "profile": g.profile,
            "arrive_t": g.arrive_t,
            "leave_t": g.leave_t,
            "gate_id": self.gates[g.gate].info.id,
            "centroid": centroid,
            "spread_m": spread,
            "wave_id": g.wave,
        }

    def _where(self, agents) -> dict:
        by_zone: dict[str, int] = {}
        for a in agents:
            key = self.world.zones[a.zone].id if a.zone >= 0 else "promenade"
            by_zone[key] = by_zone.get(key, 0) + 1
        return by_zone

    def _inspect_wave(self, wave) -> dict:
        members = [a for gid in wave["groups"] for a in self.groups[gid].members]
        inside = [a for a in members if self.INS[a.id]]
        return {
            "kind": "wave",
            "id": wave["id"],
            "label": wave["label"],
            "created_t": wave["created_t"],
            "count": wave["count"],
            "inside": len(inside),
            "queued": sum(1 for a in members if a.state == QUEUE and not self.INS[a.id]),
            "approaching": sum(1 for a in members if a.state == 0),
            "departed": sum(1 for a in members if a.state == GONE),
            "members_sample": [a.id for a in (inside or members)[:SAMPLE]],
            "by_zone": self._where(inside),
        }

    def _inspect_zone(self, zi: int) -> dict:
        zone = self.world.zones[zi]
        row = self._zone_rows()[zi]
        n = self._n()
        here = np.flatnonzero((self.ZONE[:n] == zi) & self.ONMAP[:n])
        visitors = here[self.KIND[here] == VISITOR]
        ticket = int(((self.FLAGS[visitors] & 1) > 0).sum())
        states = np.bincount(self.STATE[visitors], minlength=7)
        nxt: dict[str, int] = {}
        for i in visitors:
            a = self.agents[i]
            goal = a.manual or a.goal
            if goal is not None and not (goal.kind == "zone" and goal.zone == zi):
                key = self._dest_name(goal)
                nxt[key] = nxt.get(key, 0) + 1
        row.update(
            {
                "kind": "zone",
                "name": zone.name,
                "type": zone.type,
                "requires_ticket": zone.requires_ticket,
                "ticket_people": ticket,
                "promenade_people": len(visitors) - ticket,
                "staff": self.zone_staff[zi],
                "by_state": {STATE_KEYS[s]: int(states[s]) for s in STATE_KEYS if states[s]},
                "top_next": sorted(
                    ({"dest": k, "n": v} for k, v in nxt.items()), key=lambda item: -item["n"]
                )[:5],
                "sample": [int(i) for i in visitors[:SAMPLE]],
                "staff_ids": [int(i) for i in here[self.KIND[here] == STAFF][:SAMPLE]],
                "visits_total": self.zone_in[zi],
                "queue": len(self.gates[self.zone_gate[zi]].queue)
                if self.zone_gate[zi] >= 0
                else 0,
                "series": self._series_slice(
                    "people", f"zone:{zone.id}", "phone_devices", f"phone:{zone.id}"
                ),
            }
        )
        return row

    def _inspect_gate(self, gate) -> dict:
        info = gate.info
        row = self._gate_rows()[info.index]
        row.update(
            {
                "kind": "gate",
                "name": info.name,
                "sensor_id": info.sensor_id,
                "zone_id": self._zone_id(info.zone) or self.world.map.perimeter_id,
                "staff_ids": [
                    a.id
                    for a in self.agents
                    if a.kind == STAFF
                    and a.state != GONE
                    and a.post
                    and a.post[0] == "gate"
                    and a.post[1] == info.index
                ],
                "queue_sample": [a.id for a in list(gate.queue)[:SAMPLE]],
                "sensor": {
                    "window_s": self.sensor_window_s,
                    "window_in": gate.win_in,
                    "window_out": gate.win_out,
                    "sent_in": self.sensor_sent[info.index]["in"],
                    "sent_out": self.sensor_sent[info.index]["out"],
                },
                "series": self._series_slice(
                    "in",
                    f"gate_in:{info.id}",
                    "out",
                    f"gate_out:{info.id}",
                    "queue",
                    f"queue:{info.id}",
                ),
            }
        )
        return row

    def _inspect_path(self, e: int) -> dict:
        w = self.world
        edge = w.edges[e]
        row = self._path_rows()[e]
        n = self._n()
        on = np.flatnonzero((self.EDGE[:n] == e) & self.ONMAP[:n])
        row.update(
            {
                "kind": "path",
                "from": edge.from_id,
                "to": edge.to_id,
                "type": edge.type,
                "width_m": edge.width_m,
                "length_m": round(w.edge_len[e], 1),
                "sample": [int(i) for i in on[:SAMPLE]],
            }
        )
        return row

    def _inspect_region(self, region) -> dict:
        ids = self._region_ids(region)
        kind = self.KIND[ids]
        visitors = ids[kind == VISITOR]
        ticket = int(((self.FLAGS[visitors] & 1) > 0).sum())
        states = np.bincount(self.STATE[visitors], minlength=7)
        return {
            "kind": "region",
            "x": float(region["x"]),
            "y": float(region["y"]),
            "r": float(region["r"]),
            "people": len(visitors),
            "ticket": ticket,
            "promenade": len(visitors) - ticket,
            "devices": int(self.APP[visitors].sum()),
            "staff": int((kind == STAFF).sum()),
            "puppets": int((kind == PUPPET).sum()),
            "by_state": {STATE_KEYS[s]: int(states[s]) for s in STATE_KEYS if states[s]},
            "by_zone": self._where([self.agents[i] for i in visitors]),
            "sample": [int(i) for i in ids[:SAMPLE]],
        }

    # ------------------------------------------------------------------ hello

    @staticmethod
    def _poi_view(poi) -> dict:
        """A point of interest of the map (a stand, a toilet block, a partner's activation)."""
        view = {
            "id": poi.id,
            "name": poi.name,
            "category": poi.category,
            "x": round(poi.position[0], 1),
            "y": round(poi.position[1], 1),
            "zone_id": poi.zone_id,
        }
        for key in ("brand", "legend", "legend_section"):
            if getattr(poi, key) is not None:
                view[key] = getattr(poi, key)
        return view

    def hello(self) -> dict:
        from . import settings as settings_mod
        from .core import STAFF_ROLES
        from .dispatch import CHALLENGE_SPECS

        w = self.world
        m = w.map
        counts: dict[str, int] = {}
        for poi in m.pois:
            counts[poi.category] = counts.get(poi.category, 0) + 1
        return {
            "type": "hello",
            "protocol": 1,
            "clock": {
                "start_iso": self.lineup.start_iso,
                "tz_offset_s": self.lineup.tz_offset_s,
                "end_t": self.end_t,
                "closing_t": self.closing_t,
            },
            "map": {
                "id": m.id,
                "name": m.name,
                "width_m": m.width_m,
                "height_m": m.height_m,
                "perimeter": {
                    "id": m.perimeter_id,
                    "name": m.perimeter_name,
                    "polygon": [list(p) for p in m.perimeter],
                },
                "zones": [
                    {
                        "index": i,
                        "id": z.id,
                        "name": z.name,
                        "type": z.type,
                        "requires_ticket": z.requires_ticket,
                        "capacity": z.capacity,
                        "polygon": [list(p) for p in z.polygon],
                        "centroid": [round(c, 1) for c in w.zone_polys[i].centroid.coords[0]],
                    }
                    for i, z in enumerate(w.zones)
                ],
                "gates": [
                    {
                        "id": g.id,
                        "name": g.name,
                        "x": float(g.x),
                        "y": float(g.y),
                        "zone_id": self._zone_id(g.zone) or m.perimeter_id,
                        "sensor_id": g.sensor_id,
                    }
                    for g in w.gates
                ],
                "nodes": [
                    {"id": node.id, "kind": node.kind, "x": node.position[0], "y": node.position[1]}
                    for node in w.nodes
                ],
                "paths": [
                    {
                        "id": e.id,
                        "from": e.from_id,
                        "to": e.to_id,
                        "type": e.type,
                        "width_m": e.width_m,
                        "length_m": round(w.edge_len[i], 1),
                    }
                    for i, e in enumerate(w.edges)
                ],
                "pois": [self._poi_view(poi) for poi in m.pois],
                "queue_sensors": self.stands_hello(),
                "poi_categories": [
                    {"id": key, "label": label, "count": counts[key]}
                    for key, label in POI_LABELS
                    if counts.get(key)
                ],
            },
            "lineup": [
                {
                    "performance_id": p.performance_id,
                    "artist_id": p.artist_id,
                    "name": p.name,
                    "zone_id": p.zone_id,
                    "start_t": p.start_t,
                    "end_t": p.end_t,
                    "popularity": p.popularity,
                }
                for p in self.perfs
            ],
            "settings": [
                {**{k: v for k, v in spec.items() if k != "default"}, "value": self.s[spec["key"]]}
                for spec in settings_mod.SPECS
            ],
            "staff_roles": [{"id": k, "name": v} for k, v in STAFF_ROLES.items()],
            "challenges": CHALLENGE_SPECS,
        }
