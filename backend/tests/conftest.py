import os

# Adrese pe care nu răspunde nimic: testele nu ating servicii reale.
os.environ["DATABASE_URL"] = "postgresql+psycopg://test:test@127.0.0.1:1/test"
os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"

# Testele pornesc de la configurația unui server public, oricare ar fi mediul dezvoltatorului.
for name in ("MCP_TOKEN", "FESTFLOW_ENV", "API_PUBLIC_HOST"):
    os.environ.pop(name, None)
