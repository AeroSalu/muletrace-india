# 1. Build the web pages
FROM node:24-slim AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2. Run the API, which also serves those pages
FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/muletrace backend/muletrace
COPY docs/evaluation.json docs/evaluation.json
COPY --from=web /web/out frontend/out
RUN useradd --create-home app && mkdir -p /app/var && chown app /app/var
USER app
ENV PYTHONUNBUFFERED=1
WORKDIR /app/var
EXPOSE 8000
CMD ["sh", "-c", "exec python -m uvicorn muletrace.app:app --app-dir /app/backend --host 0.0.0.0 --port ${PORT:-8000}"]
