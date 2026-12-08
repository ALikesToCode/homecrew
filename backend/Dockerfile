# syntax=docker/dockerfile:1
FROM python:3.13-slim-trixie AS build
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
RUN pip install --no-cache-dir uv==0.13.12
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY migrations ./migrations
COPY homecrew ./homecrew

FROM python:3.13-slim-trixie
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    UPLOAD_DIR=/var/lib/homecrew/uploads \
    EXPORT_DIR=/var/lib/homecrew/exports
RUN useradd --system --uid 10001 --home-dir /app homecrew \
    && mkdir -p /var/lib/homecrew/uploads /var/lib/homecrew/exports \
    && chown -R homecrew /var/lib/homecrew
WORKDIR /app
COPY --from=build /app /app
USER homecrew
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(urllib.request.urlopen('http://127.0.0.1:8000/health/live').status != 200)"]
# X-Forwarded-For is trusted from any peer because only the web proxy can reach this port
# inside the compose network, and the proxy overwrites that header with the real client address.
CMD ["uvicorn", "homecrew.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]
