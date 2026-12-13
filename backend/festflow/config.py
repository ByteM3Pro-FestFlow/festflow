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

# După câte secunde reale fără rezultat expiră o comandă din coada simulatorului. Pauza
# simulării nu oprește acest termen.
COMMAND_EXPIRY_SECONDS = int(os.environ.get("COMMAND_EXPIRY_SECONDS", "30"))

# Setările porților pentru `/gate-staffing` (`festflow/services/gate_staffing.py`), folosite cât
# nu există un tablou operațional la zi; altfel vin din blocul lui `dispatcher`.
GATE_TARGET_WAIT_SECONDS = int(os.environ.get("GATE_TARGET_WAIT_SECONDS", "120"))
GATE_LANE_RATE_PER_MINUTE = float(os.environ.get("GATE_LANE_RATE_PER_MINUTE", "25"))
GATE_MIN_STAFF = int(os.environ.get("GATE_MIN_STAFF", "1"))
GATE_MAX_STAFF = int(os.environ.get("GATE_MAX_STAFF", "12"))

# După câte minute de tăcere a telefonului, pe ceasul evenimentului, se încheie o vizită fără
# ieșire. Căderea de rețea din demo ține 15 minute și nu trebuie să golească panoul.
VISIT_SILENCE_MINUTES = int(os.environ.get("VISIT_SILENCE_MINUTES", "30"))

# Agentul de operațiuni pornește doar cu AGENT_ENABLED (1, true sau yes) și cu cheia modelului.
# Cheia vine numai din mediu: nu se scrie în repo, în bază, în loguri sau într-un răspuns.
AGENT_ENABLED = os.environ.get("AGENT_ENABLED", "").strip().lower() in {"1", "true", "yes"}
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
