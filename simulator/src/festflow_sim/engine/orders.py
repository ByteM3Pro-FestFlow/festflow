"""Staff orders: send staff by role and count, release them by the order that sent them.

The control room moves staff one by one, by id (`staff dispatch`). An operations agent
never sees one person: it says „two gate staff to Poarta Vest”. The two commands here do
that:

- `staff_send` picks the people (the free ones, or the ones at a given post), pins them
  and sends them. It is all or nothing: a refused command changes nothing at all.
- `staff_free` unpins whoever the order still holds.

A pin made by an order ends by itself when the incident the order sent people to ends,
when the person leaves the map, when the control room re-sends or releases them by hand,
and at the end of the evening.

Nothing here draws a random number: people are chosen by walking time, then by id. An
evening without these commands is the same as before they existed.

Every refusal carries a stable code (`CommandError.code`) and a message that names the
place, the role and the numbers, never a person.
"""

from __future__ import annotations

import math

from .dispatch import ACTIVE, ROLE_NAMES, STAFFED

MAX_ORDER_COUNT = 20
# Which roles a kind of place takes: the roles the dispatcher itself sends to that kind of
# need (`_compute_needs`), plus a medic waiting in a zone, as the control room can place
# one by hand (a medic there covers no need; they are simply closer when something happens).
PLACE_ROLES = {
    "gate": ("poarta", "securitate"),
    "zone": ("securitate", "poarta", "medical"),
    "path": ("securitate", "poarta"),
}
NEED_ROLES = {
    "gate": ("poarta", "securitate"),
    "zone": ("securitate", "poarta"),
    "path": ("securitate", "poarta"),
}


class _Place:
    __slots__ = ("kind", "id", "post", "name", "challenge")

    def __init__(self, kind: str, pid: str, post, name: str, challenge=None):
        self.kind = kind
        self.id = pid
        self.post = post
        self.name = name
        self.challenge = challenge

    def ref(self) -> dict:
        return {"kind": self.kind, "id": self.id}


def _error(message: str, code: str = "invalid_command"):
    from .core import CommandError

    return CommandError(message, code=code)


class OrdersMixin:
    def _init_orders(self) -> None:
        # order id -> {"t", "to": {kind, id}, "role", "ids": the people it still pins}
        self.orders: dict[str, dict] = {}
        self.staff_order: dict[int, str] = {}  # staff id -> the order that pins them

    # ================================================================== who is free

    def _free_staff(self) -> dict[str, list]:
        """The one rule of who can be sent somewhere now without uncovering anything, per
        role, in id order. Free are those not pinned and not answering an incident who are
        on patrol, or who stand (arrived) at a post beyond what its need asks for. At a
        post, the ones who cover the need are counted first: the pinned, then the roles
        the need prefers; the rest are the surplus. Someone at a post with no open need (a
        medic at their stage, a guard in a zone that needs nobody now) is surplus. Someone
        still walking is never free. The needs are those of the last dispatch cycle."""
        free: dict[str, list] = {role: [] for role in ROLE_NAMES}
        by_need: dict = {}
        for a in self.staff_list:
            if a.challenge is not None:
                continue
            if a.post is None:
                if not a.pinned:
                    free[a.role].append(a)
            elif a.at_post:
                by_need.setdefault(a.need, []).append(a)
        for need_id, here in by_need.items():
            need = self.needs.get(need_id) if need_id else None
            asked = need.required if need is not None else 0
            prefer = NEED_ROLES.get((need_id or "").partition(":")[0], ())
            here.sort(
                key=lambda a: (
                    not a.pinned,
                    prefer.index(a.role) if a.role in prefer else len(prefer),
                )
            )
            for a in here[asked:]:
                if not a.pinned:
                    free[a.role].append(a)
        for people in free.values():
            people.sort(key=lambda a: a.id)
        return free

    def free_staff(self, role: str) -> list:
        """The free people of one role (see `_free_staff`). Reads only."""
        return self._free_staff().get(role, [])

    # ================================================================== places

    def _order_place(self, value, key: str, role: str, origin: bool) -> _Place:
        if (
            not isinstance(value, dict)
            or not isinstance(value.get("kind"), str)
            or not isinstance(value.get("id"), str)
        ):
            raise _error(f"{key}: trebuie un loc, cu kind și id")
        kind, pid = value["kind"], value["id"]
        w = self.world
        what = "plecare" if origin else "destinație"
        if kind == "poi":
            raise _error(f"Un stand nu este un loc de {what} pentru personal.", "unsupported_place")
        if kind == "incident":
            if origin:
                raise _error(
                    "Un incident nu este un loc de plecare: oamenii care răspund la el nu se iau.",
                    "unsupported_place",
                )
            number = pid[len("incident-") :] if pid.startswith("incident-") else ""
            ch = self.challenges.get(int(number)) if number.isdecimal() else None
            if ch is None or ch.state not in ACTIVE:
                raise _error(f"Incidentul „{pid}” nu există sau s-a încheiat.", "unknown_place")
            if ch.kind not in STAFFED:
                raise _error(
                    f"La „{ch.label}” nu se răspunde cu oameni la fața locului; "
                    "personalul se trimite la poarta sau în zona lui.",
                    "unsupported_place",
                )
            if role not in ch.roles:
                raise _error(
                    f"„{ch.label}” nu primește personal din rolul {ROLE_NAMES[role]}.",
                    "unsupported_place",
                )
            return _Place(kind, pid, ch.post, ch.label, ch)
        if kind == "gate":
            gi = w.gate_index.get(pid)
            if gi is None:
                raise _error(f"Poarta „{pid}” nu există.", "unknown_place")
            place = _Place(kind, pid, ("gate", gi), self.gates[gi].info.name)
        elif kind == "zone":
            zi = w.zone_index.get(pid)
            if zi is None:
                raise _error(f"Zona „{pid}” nu există.", "unknown_place")
            place = _Place(kind, pid, ("zone", zi), w.zones[zi].name)
        elif kind == "path":
            e = w.edge_index.get(pid)
            if e is None:
                raise _error(f"Aleea „{pid}” nu există.", "unknown_place")
            place = _Place(kind, pid, ("point", e, w.edge_len[e] / 2), f"aleea {pid}")
        else:
            raise _error(f"{key}: fel de loc necunoscut", "unsupported_place")
        if role not in PLACE_ROLES[kind]:
            raise _error(
                f"{place.name} nu primește personal din rolul {ROLE_NAMES[role]}.",
                "unsupported_place",
            )
        return place

    @staticmethod
    def _same_post(a_post, post) -> bool:
        """Is a staff member's post this place? A point on an alley is the alley."""
        if a_post is None:
            return False
        if post[0] == "point":
            return a_post[0] == "point" and a_post[1] == post[1]
        return a_post == post

    # ================================================================== staff_send

    def _cmd_staff_send(self, c: dict) -> dict:
        if self.t >= self.end_t:
            raise _error("Seara s-a încheiat; personalul nu mai primește ordine.", "finished")
        role = c.get("role")
        if not isinstance(role, str) or role not in ROLE_NAMES:
            raise _error("role: poarta, securitate sau medical")
        count = c.get("count")
        if isinstance(count, bool) or not isinstance(count, int):
            raise _error("count: trebuie un număr întreg")
        if not 1 <= count <= MAX_ORDER_COUNT:
            raise _error(
                f"Se trimit între 1 și {MAX_ORDER_COUNT} oameni deodată, nu {count}.",
                "out_of_range",
            )
        order = c.get("order")
        if not isinstance(order, str) or not order:
            raise _error("order: lipsește id-ul ordinului")
        if order in self.orders:
            raise _error("order: există deja un ordin cu acest id")
        to = self._order_place(c.get("to"), "to", role, origin=False)
        origin = None
        if c.get("from") is not None:
            origin = self._order_place(c["from"], "from", role, origin=True)
            if origin.ref() == to.ref():
                raise _error("Plecarea și destinația sunt același loc.")
        named = ROLE_NAMES[role]
        ch = to.challenge
        if ch is not None and count > ch.required - len(ch.responders):
            raise _error(
                f"„{ch.label}” are deja destui oameni: mai este loc pentru "
                f"{max(0, ch.required - len(ch.responders))}, s-au cerut {count}.",
                "conflict",
            )

        if origin is None:
            tiers = [[a for a in self.free_staff(role) if not self._same_post(a.post, to.post)]]
            short = (
                "Nu este liber niciun om din rolul {role}"
                if not tiers[0]
                else "Sunt liberi doar {have} din rolul {role}"
            )
        else:
            if origin.kind == "gate":
                gate = self.gates[origin.post[1]]
                target = float(self.s["disp_gate_wait_s"])
                if gate.open and self._gate_wait_s(gate) > target:
                    raise _error(
                        f"De la {origin.name} nu pleacă nimeni acum: așteptarea este peste țintă.",
                        "post_locked",
                    )
            there = [
                a
                for a in self.staff_list
                if a.role == role and a.challenge is None and self._same_post(a.post, origin.post)
            ]
            # First whoever is not pinned; then people an older order holds there, who pass
            # to this order. People pinned by hand in the control room are never taken.
            tiers = [
                [a for a in there if not a.pinned],
                [a for a in there if a.pinned and a.id in self.staff_order],
            ]
            short = (
                f"La {origin.name} nu este niciun om din rolul {{role}} care poate fi luat"
                if not any(tiers)
                else f"La {origin.name} sunt doar {{have}} din rolul {{role}} care pot fi luați"
            )
        have = sum(len(tier) for tier in tiers)
        if have < count:
            raise _error(
                short.format(have=have, role=named) + f"; s-au cerut {count}.",
                "no_staff_available",
            )
        chosen: list = []
        reachable = 0
        for tier in tiers:
            walks = [(self._walk_seconds(a, to.post), a.id, a) for a in tier]
            walks = sorted((w for w in walks if math.isfinite(w[0])), key=lambda w: w[:2])
            reachable += len(walks)
            chosen.extend(w[2] for w in walks[: count - len(chosen)])
        if len(chosen) < count:
            raise _error(
                f"La {to.name} pot ajunge doar {reachable} din cei {count} ceruți: "
                "drumul este închis.",
                "unreachable",
            )
        # Everything is checked and everyone is chosen: only now does anything move.
        ids: set[int] = set()
        text = f"Trimis la {to.name}, prin ordin"
        for a in chosen:
            self._order_drop(a)
            if ch is not None:
                self._staff_assign(
                    a, to.post, f"challenge:{ch.id}", pinned=True, challenge=ch, text=text
                )
            else:
                self._staff_assign(a, to.post, self._post_need(a, to.post), pinned=True, text=text)
            self.staff_order[a.id] = order
            ids.add(a.id)
        if ch is not None and ch.state == "open":
            ch.state = "responding"
        self.orders[order] = {"t": self.t, "to": to.ref(), "role": role, "ids": ids}
        self.dispatch_score["moves"] += count
        self.log(
            "info",
            "staff",
            f"Ordin: {count} × {named} la {to.name}"
            + (f", de la {origin.name}" if origin is not None else ""),
        )
        return {"moved": count, "order": order}

    # ================================================================== staff_free

    def _cmd_staff_free(self, c: dict) -> dict:
        if self.t >= self.end_t:
            raise _error("Seara s-a încheiat; personalul nu mai primește ordine.", "finished")
        order = c.get("order")
        if not isinstance(order, str) or not order:
            raise _error("order: lipsește id-ul ordinului")
        record = self.orders.get(order)
        held = sorted(record["ids"]) if record is not None else []
        if not held:
            raise _error(
                "Ordinul nu mai ține pe nimeni: oamenii lui au fost deja eliberați sau "
                "nu a existat.",
                "nothing_to_release",
            )
        for sid in held:
            a = self.agents[sid]
            self._order_drop(a)
            a.pinned = False
            # With the dispatcher on they stay where they are and the next cycle treats them
            # like anyone else. With it off nobody would ever move them: they go home now.
            # Someone answering an incident stays with it either way.
            if a.challenge is None and not self.s["dispatcher"]:
                self._send_home(a, "ordinul s-a încheiat")
        self.log("info", "staff", f"Ordin încheiat: {len(held)} oameni pot fi mutați din nou")
        return {"released": len(held)}

    # ================================================================== pins that end

    def _order_drop(self, a) -> None:
        """This person is no longer held by an order (they keep `pinned` as it is)."""
        order = self.staff_order.pop(a.id, None)
        if order is not None:
            self.orders[order]["ids"].discard(a.id)

    def _order_incident_over(self, a, ch) -> None:
        """The incident an order sent this person to has ended: the order lets them go."""
        order = self.staff_order.get(a.id)
        if order is not None and self.orders[order]["to"] == {
            "kind": "incident",
            "id": f"incident-{ch.id}",
        }:
            self._order_drop(a)
            a.pinned = False

    def _orders_end(self) -> None:
        """The evening is over: no order holds anyone any more."""
        for sid in sorted(self.staff_order):
            self.agents[sid].pinned = False
        self.staff_order.clear()
        for record in self.orders.values():
            record["ids"].clear()

    # ================================================================== read-outs

    def orders_status(self) -> list[dict]:
        """The orders that still hold someone, oldest first: counts only."""
        return [
            {
                "order": order,
                "t": round(record["t"], 1),
                "to": dict(record["to"]),
                "role": record["role"],
                "pinned": len(record["ids"]),
            }
            for order, record in self.orders.items()
            if record["ids"]
        ]
