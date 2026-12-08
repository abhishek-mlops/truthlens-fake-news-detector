FROM node:22-bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends python3 python3-venv \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN corepack enable && corepack prepare pnpm@10.34.9 --activate

COPY . .

RUN python3 -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
    && /opt/venv/bin/pip install --no-cache-dir -r requirements.txt

RUN pnpm install --frozen-lockfile \
    && pnpm --filter @workspace/api-server run build \
    && PORT=10000 BASE_PATH=/ pnpm --filter @workspace/truthlens run build

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHON="/opt/venv/bin/python" \
    PYTHONUNBUFFERED=1 \
    NODE_ENV=production \
    TRUTHLENS_PORT=5187 \
    TRUTHLENS_DB_PATH=/tmp/truthlens.sqlite3 \
    PORT=10000

EXPOSE 10000

CMD ["pnpm", "--filter", "@workspace/api-server", "run", "start"]
