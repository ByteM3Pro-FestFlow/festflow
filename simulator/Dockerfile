# Se construiește din rădăcina repo-ului: docker build -f simulator/Dockerfile .
FROM ghcr.io/astral-sh/uv:python3.13-trixie-slim
WORKDIR /app/simulator
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_NO_DEV=1 PYTHONUNBUFFERED=1
COPY simulator/pyproject.toml simulator/uv.lock ./
RUN uv sync --locked --no-install-project
COPY map /app/map
COPY simulator ./
RUN uv sync --locked
RUN useradd --no-create-home festflow
USER festflow
ENV PATH="/app/simulator/.venv/bin:$PATH" FESTFLOW_MAP_DIR=/app/map
EXPOSE 8765
# Python ca proces principal oprește curat la SIGINT, nu la SIGTERM.
STOPSIGNAL SIGINT
CMD ["festflow-sim", "run", "--publish", "--reset-api", "--wait-for-start", "--host", "0.0.0.0", "--port", "8765"]
