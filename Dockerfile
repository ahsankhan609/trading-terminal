# The app for a browser: the interface, and the Python backend that also serves it.
# MetaTrader 5 and the saved keys stay on Windows (backend/macro_terminal/helper.py).
# Every image is pinned, so that a build gives the same on every computer.

FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS pages
WORKDIR /app
RUN npm install --global pnpm@12.30.1
COPY app/package.json app/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY app/index.html app/tsconfig.json app/vite.config.ts app/components.json ./
COPY app/src ./src
RUN pnpm build

# The engine that works out the trades (backend/macro_terminal/orb_engine.py). It has no dependencies.
FROM rust:1-slim-trixie@sha256:80ef3a39857119e38e07dec5b547e64e0834a0454a94786fd3b4addf82d18f97 AS engine
WORKDIR /engine
COPY engine/Cargo.toml engine/Cargo.lock ./
COPY engine/src ./src
RUN cargo build --release --locked --offline

FROM python:3.14-slim-trixie@sha256:6d1ef73b35eb9aa9e2e268517bc82e2e8ec7a74dbac397b46c70b020331084d0
# LightGBM needs libgomp. The programs of PostgreSQL make and read the backups: the same major
# version as the database.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends libgomp1 postgresql-client-17 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 1000 app \
    && install --directory --owner app /data
COPY --from=ghcr.io/astral-sh/uv:0.11.18@sha256:78bc42400d77b0678ba95765305c826652ed5431f399257271dda681d0318f03 /uv /bin/uv
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --compile-bytecode --no-cache
COPY docker-compose.yml /app/
COPY backend/macro_terminal ./macro_terminal
COPY --from=engine /engine/target/release/liborb_engine.so ./macro_terminal/
RUN .venv/bin/python -m compileall -q macro_terminal
COPY --from=pages /app/dist /app/pages
ARG MT_CODE=unknown
ENV MT_CODE=$MT_CODE PYTHONUNBUFFERED=1
USER app
CMD [".venv/bin/python", "-m", "macro_terminal"]
