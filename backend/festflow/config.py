import os

# Valorile vin din infra/compose.yaml; fără ele, serviciul nu pornește.
DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ["REDIS_URL"]
