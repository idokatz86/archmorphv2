# The layout matches the repository, because the server looks for the web app in ../web/dist.
FROM node:26-slim AS web
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npx vite build

FROM ghcr.io/astral-sh/uv:python3.14-trixie-slim
WORKDIR /app/server
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY server/pyproject.toml server/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY server/src ./src
RUN uv sync --locked --no-dev
COPY --from=web /app/web/dist /app/web/dist
USER nobody
EXPOSE 8000
CMD ["/app/server/.venv/bin/uvicorn", "archmorph.app:app", "--host", "0.0.0.0", "--port", "8000"]
