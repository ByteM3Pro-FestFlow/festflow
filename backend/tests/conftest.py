import os

# Adrese pe care nu răspunde nimic: testele nu ating servicii reale.
os.environ["DATABASE_URL"] = "postgresql+psycopg://test:test@127.0.0.1:1/test"
os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"
