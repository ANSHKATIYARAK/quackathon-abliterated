FROM node:22-slim AS web-builder
WORKDIR /app/web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir uv
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
RUN uv sync --frozen --no-dev
COPY --from=web-builder /app/web/dist ./web/dist
RUN useradd --create-home app
USER app

ENV PORT=8000
EXPOSE 8000
# Render sits in front of the app, so the visitor's address comes from its forwarded header.
CMD ["sh", "-c", "exec .venv/bin/python -m uvicorn receipts.api:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips '*'"]
