# Optional Docker image (VPS / any container host). Render deploys natively
# via render.yaml, so this file is not required there.
# Build frontend, then serve it from Django with WhiteNoise.
FROM node:22-slim AS frontend
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --include=dev --no-audit --no-fund
COPY . .
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DJANGO_DEBUG=False \
    DJANGO_HOD_EMAIL=hod@cdgi.local \
    DJANGO_HOD_PASSWORD=Demo@12345 \
    DJANGO_HOD_FULL_NAME="Demo HOD"
WORKDIR /app/backend
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
# Bring in the built frontend (settings.py looks for ../dist).
COPY --from=frontend /app/dist /app/dist
RUN python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["sh", "/app/backend/entrypoint.sh"]
