# Build frontend, then serve via Django (single image).
FROM node:20-slim AS frontend
WORKDIR /app
COPY package*.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM python:3.13-slim
WORKDIR /app/backend
ENV PYTHONUNBUFFERED=1
ENV DJANGO_DEBUG=False
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/ ./
# Bring in the built frontend
COPY --from=frontend /app/dist /app/dist
RUN python manage.py collectstatic --noinput
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate && python manage.py create_hod --update-password 2>/dev/null; gunicorn odrms.wsgi:application --bind 0.0.0.0:$PORT --workers 2 --timeout 120"]