"""A notification to visitors, and how they react to it.

The operations agent can tell visitors something: „Muzeul Planetelor is quiet now”, „the
bars in Berărie are free”. Only phones with the app can be reached. When the
notification proposes a zone, a share of the groups it reached change their plan and go
there, as free agents: nobody is directed by hand, and after the visit they decide for
themselves again.

- **Reached:** a visitor (not staff, not a puppet) with the app who is in the audience:
  inside a zone, within reach of a stand, at a site entrance (queuing, or on the way and
  due within half an hour), or anywhere inside the site.
- **Reacting:** each reached group gets one draw from the notification's own generator;
  under the share, it wants to go. It goes only if it can: nobody in it is directed by
  hand, it is not leaving, the zone is usable for it, it is not already there, and it is
  not committed to a concert (a ticket group whose next favourite plays now or starts
  within half an hour).
- **Without a proposal** the notification is only information: phones are counted, no
  draw is made, nobody moves.

The share of groups that react is an assumption of the simulation, not a measured figure.

What is not built yet: proposing another entrance (moving people between gates), and
shortening the stand queues in the place people leave. A stand's queue follows the crowd
around it by itself, over the next minutes, as its arrivals are drawn from who is near.

An evening without a `notify` command is the same as before this file existed: the
generator is created but never drawn from.
"""

from __future__ import annotations

import random

import numpy as np

from .queues import KINDS

REACT_SHARE = 0.35  # the share of reached groups that follow a proposal, by default
GATE_HORIZON_S = 1800.0  # people on the way count for a gate audience if due within this
FAV_GUARD_S = 1800.0  # a fan whose favourite starts within this does not leave for a zone
TEXT_MAX = 180
KEPT = 50  # how many notifications the engine remembers


def _error(message: str, code: str = "invalid_command"):
    from .core import CommandError

    return CommandError(message, code=code)


class NotifyMixin:
    def _init_notify(self) -> None:
        # Its own generator: who reacts never draws from the evening's generators.
        self.notify_rng = random.Random(int(self.s["seed"]) * 1_000_003 + 0x4E07)
        self.notifications: list[dict] = []
        self._notify_seq = 0

    # ================================================================== who is reached

    def _notify_inside(self) -> list:
        from .core import GONE, VISITOR

        return [
            a
            for a in self.agents
            if a.kind == VISITOR and a.arrived_t is not None and a.state != GONE
        ]

    def _notify_stand(self, value, key: str) -> int:
        poi = value[len("senzor-") :] if isinstance(value, str) else None
        i = self.stand_index.get(poi) if poi else None
        if i is None or not value.startswith("senzor-"):
            raise _error(f"{key}: „{value}” nu este un stand cu coadă.", "unknown_place")
        return i

    def _notify_zone(self, value, key: str) -> int:
        zi = self.world.zone_index.get(value) if isinstance(value, str) else None
        if zi is None:
            raise _error(f"{key}: zona „{value}” nu există.", "unknown_place")
        return zi

    def _notify_gate(self, value, key: str):
        gi = self.world.gate_index.get(value) if isinstance(value, str) else None
        if gi is None:
            raise _error(f"{key}: poarta „{value}” nu există.", "unknown_place")
        gate = self.gates[gi]
        if gate.info.zone >= 0:
            raise _error(
                f"{gate.info.name} nu este o intrare în complex; notificarea merge doar acolo.",
                "unsupported_place",
            )
        return gate

    def _notify_audience(self, audience) -> tuple[str, list, str]:
        """`(kind, people, name)`: the visitors in the audience, with or without the app."""
        from .core import APPROACH, QUEUE, VISITOR

        if not isinstance(audience, dict) or len(audience) != 1:
            raise _error("audience: exact una dintre zone, stand, gate, region, all")
        kind, value = next(iter(audience.items()))
        if kind == "all":
            if value is not True:
                raise _error("audience: all trebuie să fie true")
            return kind, self._notify_inside(), "toată incinta"
        if kind == "zone":
            zi = self._notify_zone(value, "audience")
            people = [a for a in self._notify_inside() if a.zone == zi]
            return kind, people, self.world.zones[zi].name
        if kind in ("stand", "region"):
            if kind == "stand":
                i = self._notify_stand(value, "audience")
                p = self.stands[i]
                x, y = float(p.position[0]), float(p.position[1])
                r = float(KINDS[p.category]["reach_m"])
                name = f"zona standului {p.name}"
            else:
                try:
                    x, y, r = float(value["x"]), float(value["y"]), float(value["r"])
                except (KeyError, TypeError, ValueError) as error:
                    raise _error("audience: regiunea are nevoie de x, y și r") from error
                name = "regiunea aleasă"
            inside = self._notify_inside()
            idx = np.array([a.id for a in inside if self.ONMAP[a.id]], dtype=np.int64)
            if not len(idx):
                return kind, [], name
            px, py = self.positions(idx)
            near = idx[(px - x) ** 2 + (py - y) ** 2 <= r * r]
            return kind, [self.agents[int(i)] for i in near], name
        if kind == "gate":
            gate = self._notify_gate(value, "audience")
            gi = gate.info.index
            until = self.t + GATE_HORIZON_S
            people = []
            for g in self.groups.values():
                if g.gate != gi or g.profile == "no_show":
                    continue
                for a in g.members:
                    if a.kind != VISITOR or a.arrived_t is not None:
                        continue
                    if a.state == QUEUE or (a.state == APPROACH and self.t <= g.arrive_t <= until):
                        people.append(a)
            people.sort(key=lambda a: a.id)
            return kind, people, gate.info.name
        raise _error("audience: exact una dintre zone, stand, gate, region, all")

    def _notify_suggestion(self, suggest, audience_kind: str, audience) -> tuple[int, str]:
        if not isinstance(suggest, dict) or len(suggest) != 1:
            raise _error("suggest: exact una dintre zone, stand, gate")
        kind, value = next(iter(suggest.items()))
        if kind == "gate":
            self._notify_gate(value, "suggest")
            raise _error(
                "Simulatorul nu mută încă oamenii de la o intrare la alta; notificarea "
                "se poate trimite fără propunere sau cu o zonă.",
                "unsupported_place",
            )
        if audience_kind == "gate":
            raise _error(
                "Celor de la o intrare li se poate propune doar altă intrare.",
                "unsupported_place",
            )
        if kind == "stand":
            i = self._notify_stand(value, "suggest")
            zi = int(self.q_zone[i])
            if zi < 0:
                raise _error(
                    f"{self.stands[i].name} nu este într-o zonă; se propune o zonă sau un "
                    "stand dintr-o zonă.",
                    "unsupported_place",
                )
        elif kind == "zone":
            zi = self._notify_zone(value, "suggest")
        else:
            raise _error("suggest: exact una dintre zone, stand, gate")
        zone = self.world.zones[zi]
        if audience_kind == "zone" and audience.get("zone") == zone.id:
            raise _error(
                f"{zone.name} este chiar locul celor anunțați; se propune alt loc.",
                "unsupported_place",
            )
        gi = self.zone_gate[zi]
        if self.zone_closed[zi] or (gi >= 0 and not self.gates[gi].open):
            raise _error(f"{zone.name} este închisă acum.", "conflict")
        if self.zone_people[zi] >= self.zone_capacity[zi]:
            raise _error(f"{zone.name} este plină acum.", "conflict")
        return zi, zone.name

    # ================================================================== the command

    def _cmd_notify(self, c: dict) -> dict:
        if self.t >= self.end_t:
            raise _error("Seara s-a încheiat; nu se mai trimit notificări.", "finished")
        text = c.get("text", "")
        if not isinstance(text, str) or len(text) > TEXT_MAX:
            raise _error(f"text: cel mult {TEXT_MAX} de caractere")
        share = c.get("share", REACT_SHARE)
        if isinstance(share, bool) or not isinstance(share, (int, float)) or not 0 <= share <= 1:
            raise _error("share: între 0 și 1", "out_of_range")
        kind, people, where = self._notify_audience(c.get("audience"))
        target = None
        if c.get("suggest") is not None:
            target = self._notify_suggestion(c["suggest"], kind, c["audience"])
        # Nothing was drawn and nothing changed up to here: a refusal leaves no trace.

        reached = [a for a in people if a.app]
        groups: dict[int, object] = {}
        for a in reached:
            groups.setdefault(a.group.id, a.group)
        reacting = []
        if target is not None:
            zi, zone_name = target
            for gid in sorted(groups):
                g = groups[gid]
                wants = self.notify_rng.random() < share  # one draw per reached group
                if wants and self._notify_eligible(g, zi):
                    reacting.append(g)
            for g in reacting:
                for a in g.members:
                    if a.arrived_t is not None and a.manual is None:
                        self._note(a, f"Notificare: merge la {zone_name}")
                g.first_goal = zi
                self._group_decide(g)
        self._notify_seq += 1
        people_reacting = sum(self._notify_group_inside(g) for g in reacting)
        record = {
            "id": self._notify_seq,
            "t": round(self.t, 1),
            "audience": dict(c["audience"]),
            "suggest": dict(c["suggest"]) if c.get("suggest") is not None else None,
            "text": text,
            "notified": len(reached),
            "groups": len(reacting),
            "reacted": people_reacting,
        }
        self.notifications.append(record)
        del self.notifications[:-KEPT]
        line = f"Notificare către {len(reached)} telefoane ({where})"
        if target is not None:
            line += f": {len(reacting)} grupuri ({people_reacting} oameni) pleacă spre {target[1]}"
        if text:
            line += f" — „{text}”"
        self.log("info", "notify", line)
        return {
            "notification_id": record["id"],
            "notified": record["notified"],
            "groups": record["groups"],
            "reacted": record["reacted"],
        }

    def _notify_group_inside(self, g) -> int:
        from .core import GONE

        return sum(1 for a in g.members if a.arrived_t is not None and a.state != GONE)

    def _notify_eligible(self, g, zi: int) -> bool:
        """Can this group follow a proposal to go to zone `zi`? Reads only."""
        from .core import GONE

        t = self.t
        inside = [a for a in g.members if a.arrived_t is not None and a.state != GONE]
        if not inside or any(a.manual is not None for a in inside):
            return False
        if t >= self.closing_t or (g.leave_t is not None and t >= g.leave_t):
            return False
        if g.goal is not None and g.goal.kind == "exit":
            return False
        zone = self.world.zones[zi]
        if not self._zone_usable(g, zi) or (zone.requires_ticket and not g.ticket):
            return False
        if all(a.zone == zi for a in inside):
            return False
        if g.ticket and g.favs:
            p = self._next_fav(g)
            if p is not None and p.start_t - t < FAV_GUARD_S:
                return False  # their concert is on, or about to start
        return True
