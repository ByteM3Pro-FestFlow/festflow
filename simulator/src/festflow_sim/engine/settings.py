"""Every knob of the simulation, with its range. `live` ones change mid-run."""

from __future__ import annotations


def _n(key, label, group, default, lo, hi, step, unit="", live=True, help=""):
    return {
        "key": key,
        "label": label,
        "group": group,
        "type": "number",
        "min": lo,
        "max": hi,
        "step": step,
        "unit": unit,
        "live": live,
        "default": default,
        "help": help,
    }


def _b(key, label, group, default, live=True, help=""):
    return {
        "key": key,
        "label": label,
        "group": group,
        "type": "bool",
        "live": live,
        "default": default,
        "help": help,
    }


P, M, A, G, T = "Populație", "Mișcare", "Atracție", "Porți", "Telefoane"
D = "Dispecer"
S = "Senzori și cozi"

SPECS = [
    _n(
        "people",
        "Oameni în scenariu",
        P,
        6000,
        0,
        30000,
        100,
        live=False,
        help="Câți oameni vin în seara simulată, cu sau fără aplicație.",
    ),
    _n(
        "ticket_share",
        "Pondere cu bilet",
        P,
        0.6,
        0,
        1,
        0.05,
        live=False,
        help="Restul vin doar pe promenadă.",
    ),
    _n(
        "app_share",
        "Pondere cu aplicația",
        P,
        0.35,
        0.01,
        1,
        0.01,
        live=False,
        help="Doar ei trimit evenimente; senzorii îi numără pe toți.",
    ),
    _n(
        "seed",
        "Sămânță",
        P,
        12,
        0,
        99999,
        1,
        live=False,
        help="Aceeași sămânță și aceleași comenzi dau aceeași seară.",
    ),
    _n(
        "late_share",
        "Întârziați",
        P,
        0.15,
        0,
        1,
        0.01,
        live=False,
        help="Ajung cu 10–60 de minute după ce și-au propus.",
    ),
    _n("no_show_share", "Nu mai vin", P, 0.05, 0, 1, 0.01, live=False),
    _n("night_owl_share", "Rămân până la închidere", P, 0.12, 0, 1, 0.01, live=False),
    _n(
        "early_leaver_share", "Vin doar pentru favoritul principal", P, 0.10, 0, 1, 0.01, live=False
    ),
    _n(
        "west_gate_share",
        "Sosiri pe la Vest",
        P,
        0.65,
        0,
        1,
        0.05,
        live=False,
        help="Parcarea, gara și autobuzul sunt la vest; marea este la est.",
    ),
    _n("staff_gate", "Personal la fiecare poartă", P, 2, 0, 20, 1, live=False),
    _n("staff_security", "Personal de securitate", P, 8, 0, 100, 1, live=False),
    _n("staff_medical", "Personal medical", P, 2, 0, 20, 1, live=False),
    _n(
        "walk_speed",
        "Viteza de mers",
        M,
        1.15,
        0.4,
        2.5,
        0.05,
        "m/s",
        help="Media; fiecare om are propriul ritm în jurul ei.",
    ),
    _b(
        "congestion",
        "Aglomerația încetinește mersul",
        M,
        True,
        help="Pe o alee plină se merge mai încet, iar rutele o ocolesc.",
    ),
    _n("dwell_mult", "Durata șederilor", M, 1.0, 0.2, 4, 0.1, "×"),
    _n("lead_min", "Cu cât timp înainte merg la favorit", M, 15, 0, 60, 1, "min"),
    _n("pull_bar", "Berăria", A, 1.0, 0, 5, 0.1, "×"),
    _n("pull_stand", "Food Corner", A, 1.0, 0, 5, 0.1, "×"),
    _n("pull_attraction", "Atracțiile", A, 1.0, 0, 5, 0.1, "×"),
    _n("pull_stage", "Scenele cu acces liber și The Fool", A, 1.0, 0, 5, 0.1, "×"),
    _n("pull_stroll", "Plimbarea pe promenadă", A, 0.8, 0, 5, 0.1, "×"),
    _n("pull_arena_idle", "Arena, la artiști nefavoriți", A, 0.6, 0, 5, 0.1, "×"),
    _n(
        "gate_rate",
        "Treceri pe culoar",
        G,
        25,
        1,
        120,
        1,
        "/min",
        help="Câți oameni trec pe minut printr-un culoar al unei porți.",
    ),
    _n(
        "gps_noise",
        "Eroarea GPS",
        T,
        1.0,
        0,
        5,
        0.1,
        "×",
        help="1× înseamnă 5–15 m, ca în documentație.",
    ),
    _n(
        "fix_interval",
        "Interval între poziții",
        T,
        15,
        5,
        60,
        5,
        "s",
        help="La cât timp își verifică telefonul zona.",
    ),
    _n(
        "location_interval",
        "Interval între punctele trimise",
        T,
        90,
        30,
        300,
        10,
        "s",
        help="Un punct de locație la 1–2 minute; valoarea este media.",
    ),
    _n(
        "visit_confirm_s",
        "Confirmarea vizitei",
        T,
        120,
        0,
        600,
        10,
        "s",
        help="Timp continuu în zonă până când telefonul trimite intrarea.",
    ),
    _b(
        "approach_zones",
        "Zone de apropiere",
        T,
        False,
        live=False,
        help="Pe drum, telefoanele spun și zona de apropiere prin care trec, deci intrarea "
        "spre care vin. Oprit, trimit doar inelele de distanță.",
    ),
    _b(
        "dispatcher",
        "Dispecer automat",
        D,
        False,
        help="Mută singur personalul acolo unde este nevoie. Oprit, doar arată ce lipsește.",
    ),
    _n(
        "disp_gate_wait_s",
        "Așteptare țintă la porți",
        D,
        120,
        30,
        900,
        10,
        "s",
        help="Peste ea, poarta cere culoare în plus, deci personal.",
    ),
    _n(
        "disp_gate_min",
        "Personal minim la o poartă deschisă",
        D,
        1,
        0,
        5,
        1,
    ),
    _n(
        "disp_people_per_guard",
        "Vizitatori la un om de securitate",
        D,
        600,
        50,
        5000,
        50,
        help="Câți oameni dintr-o zonă poate supraveghea un om de securitate.",
    ),
    _n(
        "disp_path_density",
        "Densitate la care o alee cere un steward",
        D,
        1.2,
        0.3,
        4,
        0.1,
        "oameni/m²",
    ),
    _n(
        "disp_min_stay_s",
        "Timp minim la un post",
        D,
        300,
        0,
        3600,
        30,
        "s",
        help="Cât rămâne cineva unde a fost trimis înainte să poată fi mutat din nou.",
    ),
    _n(
        "disp_medical_deadline_s",
        "Termen pentru o urgență medicală",
        D,
        360,
        30,
        1800,
        30,
        "s",
        help="Dacă nu ajunge niciun medic în acest timp, provocarea este pierdută.",
    ),
    _n(
        "disp_security_deadline_s",
        "Termen pentru un incident de securitate",
        D,
        360,
        30,
        1800,
        30,
        "s",
    ),
    _n(
        "disp_fail_wait_s",
        "Așteptare la care un val este pierdut",
        D,
        600,
        60,
        3600,
        30,
        "s",
        help="Dacă așteptarea la o intrare trece de ea, provocarea de la poartă este pierdută.",
    ),
    _n(
        "queue_demand",
        "Cerere la standuri",
        S,
        1.0,
        0,
        3,
        0.1,
        "×",
        help="Cât de des merg oamenii la baruri, mâncare, toalete, activări și atracții. "
        "La 0 nu se mai formează cozi.",
    ),
    _n(
        "autowalk_stop_wall_s",
        "Oprirea minimă a unui telefon real care merge singur",
        T,
        20,
        5,
        120,
        5,
        "s reale",
        help="Cât stă cel puțin într-o zonă, în secunde reale, un telefon real care merge "
        "singur: cât îi trebuie iPhone-ului să confirme vizita. Pe ceasul serii, oprirea "
        "are oricum cel puțin 2 minute.",
    ),
]

BY_KEY = {s["key"]: s for s in SPECS}


def defaults() -> dict:
    return {s["key"]: s["default"] for s in SPECS}


def coerce(key: str, value):
    """Validate one value against its spec. Raises ValueError with a readable message."""
    spec = BY_KEY.get(key)
    if spec is None:
        raise ValueError(f"setare necunoscută: {key}")
    if spec["type"] == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"{key}: trebuie true sau false")
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{key}: trebuie un număr")
    if not spec["min"] <= value <= spec["max"]:
        raise ValueError(f"{key}: între {spec['min']} și {spec['max']}")
    if isinstance(spec["default"], int) and not isinstance(spec["default"], bool):
        return int(round(value))
    return float(value)
