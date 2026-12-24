# Backend image. The frontend is a separate Vite app (frontend/).
# Build:  docker build -t finance-platform-backend .
# Run:    docker run -e SECRET_KEY=<long-random> -p 5000:5000 finance-platform-backend
FROM python:3.12-slim

WORKDIR /app

COPY backend/requirements.lock ./requirements.lock
RUN pip install --no-cache-dir -r requirements.lock

COPY params.json ./params.json
COPY backend/ ./backend/

RUN useradd --create-home appuser && chown -R appuser /app
USER appuser

WORKDIR /app/backend
ENV HOST=0.0.0.0 PORT=5000
EXPOSE 5000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:5000/')" || exit 1

CMD ["python", "app.py"]
