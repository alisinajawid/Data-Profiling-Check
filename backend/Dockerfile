# The API as one container (AWS Lightsail containers, App Runner, Render, Fly.io...).
# Build from Coding/backend:  docker build -t tidyset-api .
# Settings come from environment variables (see .env.example); never bake a .env into the image.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini .
COPY migrations ./migrations
COPY app ./app

RUN useradd --create-home api && mkdir -p /data && chown api /data
USER api
ENV ENVIRONMENT=production LOG_FORMAT=json DATASET_STORAGE_DIR=/data/datasets UPLOAD_TMP_DIR=/data/uploads
EXPOSE 8000

# Database changes are not run here: run "python -m alembic upgrade head" once per release.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
