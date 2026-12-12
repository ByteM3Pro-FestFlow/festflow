import os

# Valorile vin din infra/compose.yaml; fără ele, serviciul nu pornește.
DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ["REDIS_URL"]

# Orice altceva decât „local” se tratează ca server public.
IS_LOCAL = os.environ.get("FESTFLOW_ENV") == "local"

# Numele public al API-ului, acceptat de MCP în antetul Host.
API_PUBLIC_HOST = os.environ.get("API_PUBLIC_HOST", "api.andreinita.com")

# Tokenul fix cu care Claude apelează /mcp. Nu se scrie în repo și nici în loguri.
MCP_TOKEN = os.environ.get("MCP_TOKEN", "").strip()

# Contractul are un singur token pentru tot demo-ul, deci /v1 îl folosește pe același.
API_TOKEN = MCP_TOKEN
