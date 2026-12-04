# ============================================================
# STAGE 1 - BUILD FRONTEND
# ============================================================
FROM node:22-bookworm-slim AS frontend-build

WORKDIR /build/web

COPY web/package.json web/package-lock.json ./

RUN npm ci

COPY web/ ./

RUN npm run build


# ============================================================
# STAGE 2 - PYTHON BACKEND
# ============================================================
FROM python:3.12-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=80

COPY requirements.txt ./

RUN pip install --no-cache-dir -r requirements.txt gunicorn

COPY app.py ./

COPY --from=frontend-build /build/web/dist ./web/dist

EXPOSE 80

CMD ["gunicorn", "--bind", "0.0.0.0:80", "--workers", "2", "--threads", "4", "--timeout", "120", "--access-logfile", "-", "--error-logfile", "-", "app:app"]