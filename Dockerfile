FROM ghcr.io/astral-sh/uv:0.13.7 AS uv
FROM python:3.11-slim AS deps
WORKDIR /srv
COPY --from=uv /uv /usr/local/bin/uv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache --no-python-downloads

FROM node:22-alpine AS frontend
WORKDIR /ui
COPY console/package*.json ./
RUN npm ci
COPY console/ ./
RUN npm run build

FROM nginxinc/nginx-unprivileged:alpine AS console
COPY --from=frontend /ui/dist /usr/share/nginx/html
COPY deployment/nginx.conf /etc/nginx/conf.d/default.conf
USER 101
EXPOSE 8080

FROM python:3.11-slim AS runtime
WORKDIR /srv
ENV PATH="/srv/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=deps /srv/.venv /srv/.venv
COPY app app
COPY simulator simulator
COPY migrations migrations
COPY alembic.ini .
RUN mkdir /srv/.fleetlink-state && chown 10001:10001 /srv/.fleetlink-state
USER 10001:10001
EXPOSE 8000
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
