import os

# Valorile vin din infra/compose.yaml; fără ele, serviciul nu pornește.
DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ["REDIS_URL"]

# Orice altceva decât „local” se tratează ca server public.
IS_LOCAL = os.environ.get("FESTFLOW_ENV") == "local"

# Numele public al API-ului, acceptat de MCP în antetul Host.
API_PUBLIC_HOST = os.environ.get("API_PUBLIC_HOST", "api.andreinita.com")

# Paginile care pot apela API-ul direct din browser: panoul public și cel pornit pe laptop.
WEB_ORIGINS = ["https://festflow.andreinita.com", "http://localhost:3000", "http://127.0.0.1:3000"]

# Tokenul fix cu care Claude apelează /mcp. Nu se scrie în repo și nici în loguri.
MCP_TOKEN = os.environ.get("MCP_TOKEN", "").strip()

# Contractul are un singur token pentru tot demo-ul, deci /v1 îl folosește pe același.
API_TOKEN = MCP_TOKEN

# După câte secunde reale fără un tablou operațional nou, fără timpul de pauză, tabloul nu mai
# este la zi (`status: no_data`).
OPERATIONS_STALE_SECONDS = int(os.environ.get("OPERATIONS_STALE_SECONDS", "60"))

# Setările porților pentru `/gate-staffing` (`festflow/services/gate_staffing.py`), folosite cât
# nu există un tablou operațional la zi; altfel vin din blocul lui `dispatcher`.
GATE_TARGET_WAIT_SECONDS = int(os.environ.get("GATE_TARGET_WAIT_SECONDS", "120"))
GATE_LANE_RATE_PER_MINUTE = float(os.environ.get("GATE_LANE_RATE_PER_MINUTE", "25"))
GATE_MIN_STAFF = int(os.environ.get("GATE_MIN_STAFF", "1"))
GATE_MAX_STAFF = int(os.environ.get("GATE_MAX_STAFF", "12"))

# Pragurile detectorului de probleme (`festflow/services/situation.py`, `/situation`). Raportul
# ocupare ÷ capacitate de la care o zonă este „Aproape plin” și de la care este „Peste capacitate”;
# secundele de așteptare la un stand, sau oamenii la coadă când citirea nu are așteptare (strict
# peste); secundele până la termenul unui incident, pe ceasul evenimentului; secundele până la
# vârful prognozat; secundele de la ultima locație după care locațiile sunt vechi.
SITUATION_ZONE_NEAR_RATIO = float(os.environ.get("SITUATION_ZONE_NEAR_RATIO", "0.8"))
SITUATION_ZONE_OVER_RATIO = float(os.environ.get("SITUATION_ZONE_OVER_RATIO", "1.0"))
SITUATION_STAND_WAIT_SECONDS = int(os.environ.get("SITUATION_STAND_WAIT_SECONDS", "480"))
SITUATION_STAND_WAITING = int(os.environ.get("SITUATION_STAND_WAITING", "10"))
SITUATION_INCIDENT_DEADLINE_SECONDS = int(
    os.environ.get("SITUATION_INCIDENT_DEADLINE_SECONDS", "120")
)
SITUATION_PEAK_SECONDS = int(os.environ.get("SITUATION_PEAK_SECONDS", "1200"))
SITUATION_LOCATION_STALE_SECONDS = int(os.environ.get("SITUATION_LOCATION_STALE_SECONDS", "300"))

# După câte secunde reale fără rezultat expiră o comandă din coada simulatorului. Pauza
# simulării nu oprește acest termen.
COMMAND_EXPIRY_SECONDS = int(os.environ.get("COMMAND_EXPIRY_SECONDS", "30"))

# După câte minute de tăcere a telefonului, pe ceasul evenimentului, se încheie o vizită fără
# ieșire. Căderea de rețea din demo ține 15 minute și nu trebuie să golească panoul.
VISIT_SILENCE_MINUTES = int(os.environ.get("VISIT_SILENCE_MINUTES", "30"))

# Cifrele pe intrări din zonele de apropiere (`gates` pe `/approach-rings`, `arrivals_source:
# approach_zones` pe `/gate-staffing`) apar doar cu APPROACH_ZONES_ENABLED (1, true sau yes).
# Oprit, răspunsurile sunt cele de dinainte; zona numită de un `approach` se păstrează oricum.
APPROACH_ZONES_ENABLED = os.environ.get("APPROACH_ZONES_ENABLED", "").strip().lower() in {
    "1", "true", "yes",
}  # fmt: skip

# Agentul de operațiuni pornește doar cu AGENT_ENABLED (1, true sau yes) și cu cheia modelului.
# Cheia vine numai din mediu: nu se scrie în repo, în bază, în loguri sau într-un răspuns. Codul
# ține doar dacă există; valoarea ei o citește SDK-ul, din mediu.
AGENT_ENABLED = os.environ.get("AGENT_ENABLED", "").strip().lower() in {"1", "true", "yes"}
ANTHROPIC_API_KEY_SET = bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())

# Limitele agentului de operațiuni (`festflow/services/guardrails.py`). Secundele sunt pe ceasul
# evenimentului, în afară de AGENT_PROPOSAL_REAL_SECONDS și AGENT_UNDO_REAL_SECONDS, care sunt
# secunde reale.
AGENT_MAX_STAFF_PER_MOVE = int(os.environ.get("AGENT_MAX_STAFF_PER_MOVE", "4"))
AGENT_MIN_STAFF_GATE = int(os.environ.get("AGENT_MIN_STAFF_GATE", "1"))
AGENT_MIN_STAFF_SECURITY = int(os.environ.get("AGENT_MIN_STAFF_SECURITY", "1"))
AGENT_MIN_STAFF_MEDICAL = int(os.environ.get("AGENT_MIN_STAFF_MEDICAL", "1"))
AGENT_POST_COOLDOWN_SECONDS = int(os.environ.get("AGENT_POST_COOLDOWN_SECONDS", "300"))
AGENT_NOTIFICATION_TARGET_SECONDS = int(os.environ.get("AGENT_NOTIFICATION_TARGET_SECONDS", "900"))
AGENT_NOTIFICATION_WINDOW_SECONDS = int(os.environ.get("AGENT_NOTIFICATION_WINDOW_SECONDS", "3600"))
AGENT_NOTIFICATIONS_PER_WINDOW = int(os.environ.get("AGENT_NOTIFICATIONS_PER_WINDOW", "6"))
AGENT_MAX_GATE_LANES_INCREASE = int(os.environ.get("AGENT_MAX_GATE_LANES_INCREASE", "2"))
AGENT_PROPOSAL_EVENT_SECONDS = int(os.environ.get("AGENT_PROPOSAL_EVENT_SECONDS", "600"))
AGENT_PROPOSAL_REAL_SECONDS = int(os.environ.get("AGENT_PROPOSAL_REAL_SECONDS", "60"))
AGENT_UNDO_EVENT_SECONDS = int(os.environ.get("AGENT_UNDO_EVENT_SECONDS", "1800"))
AGENT_UNDO_REAL_SECONDS = int(os.environ.get("AGENT_UNDO_REAL_SECONDS", "120"))
# Cât timp, după ce un om a anulat o acțiune, agentul nu atinge din nou același lucru.
AGENT_UNDO_HOLD_SECONDS = int(os.environ.get("AGENT_UNDO_HOLD_SECONDS", "1800"))
# Secunde reale după care eliberarea automată a unei mutări se trimite din nou, dacă ultima
# comandă inversă a expirat fără rezultat sau a fost refuzată (`services/decisions.py`, D8.4).
AGENT_RELEASE_RETRY_SECONDS = int(os.environ.get("AGENT_RELEASE_RETRY_SECONDS", "60"))

# Declanșatorii buclei agentului (`festflow/services/agent_triggers.py`). Secundele sunt pe ceasul
# evenimentului.
AGENT_TRIGGER_SEVERITY = float(os.environ.get("AGENT_TRIGGER_SEVERITY", "0.6"))
AGENT_WORSENED_BY = float(os.environ.get("AGENT_WORSENED_BY", "0.15"))
AGENT_HEARTBEAT_SECONDS = int(os.environ.get("AGENT_HEARTBEAT_SECONDS", "600"))
AGENT_MIN_GAP_SECONDS = int(os.environ.get("AGENT_MIN_GAP_SECONDS", "60"))

# Apelul la model (`festflow/services/agent_model.py`). Cheia API-ului o citește doar SDK-ul, din
# `ANTHROPIC_API_KEY`; codul de aici nu o citește. AGENT_EFFORT este unul dintre `low`, `medium`,
# `high`, `xhigh`, `max`. AGENT_FALLBACKS pornește reîncercarea pe modelul de rezervă al API-ului
# când modelul refuză; se oprește cu `0`, `false`, `no` sau `off`. AGENT_TIMEOUT_SECONDS sunt
# secunde reale, pentru o încercare.
AGENT_EFFORT = os.environ.get("AGENT_EFFORT", "low").strip()
AGENT_FALLBACKS = os.environ.get("AGENT_FALLBACKS", "1").strip().lower() not in {
    "0", "false", "no", "off",
}  # fmt: skip
AGENT_TIMEOUT_SECONDS = float(os.environ.get("AGENT_TIMEOUT_SECONDS", "60"))

# Bucla agentului (`festflow/services/agent.py`). AGENT_POLL_SECONDS: secunde reale între două
# treceri. AGENT_STALE_EVENT_SECONDS: cu cât se poate mișca ceasul evenimentului cât se gândește
# modelul fără ca situația să fie verificată din nou. AGENT_SCRIPTED (1, true sau yes) pune în
# locul modelului unul cu reguli fixe, fără rețea și fără cheie (`agent_scripted.py`), pentru
# verificări.
# Cele trei setări ale buclei se citesc ca numere, iar un text care nu este număr rămâne text:
# `agent.settings()` le verifică intervalele la pornirea buclei și oprește aplicația cu numele
# setării. Cu agentul oprit, nimic nu le verifică.


def _loop_number(name: str, default: str) -> float | str:
    text = os.environ.get(name, default)
    try:
        return float(text)
    except ValueError:
        return text


AGENT_POLL_SECONDS = _loop_number("AGENT_POLL_SECONDS", "2")
# După un apel eșuat la model, câte secunde reale nu mai pleacă niciun apel pentru acel eveniment,
# orice l-ar declanșa.
AGENT_RETRY_SECONDS = _loop_number("AGENT_RETRY_SECONDS", "15")
AGENT_STALE_EVENT_SECONDS = _loop_number("AGENT_STALE_EVENT_SECONDS", "180")
AGENT_SCRIPTED = os.environ.get("AGENT_SCRIPTED", "").strip().lower() in {"1", "true", "yes"}
