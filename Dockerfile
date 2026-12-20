# Stage 1: build the React/Vite SPA
FROM node:24-bookworm-slim AS frontend
WORKDIR /frontend
COPY math_blitz/package.json math_blitz/package-lock.json ./
RUN npm ci
COPY math_blitz/ ./
RUN npm run build

# Stage 2: FastAPI + static SPA on one origin
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STATIC_DIR=/app/static
WORKDIR /app
COPY requirements-base.txt requirements-unix.txt ./
RUN pip install --no-cache-dir -r requirements-unix.txt
COPY backend/ ./backend/
COPY --from=frontend /frontend/dist ./static
WORKDIR /app/backend
EXPOSE 8000
# main.py allows multiple workers only when REDIS_URL is configured.
CMD ["python", "main.py"]
