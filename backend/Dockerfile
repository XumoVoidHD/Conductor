FROM python:3.13-slim

WORKDIR /app/backend

RUN apt-get update \
    && apt-get install -y --no-install-recommends libpq5 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/alembic.ini .
COPY backend/alembic/ alembic/
COPY backend/app/ app/
COPY backend/entrypoint.sh .
COPY shared/ /app/shared/
COPY strategies/ /app/strategies/

RUN chmod +x /app/backend/entrypoint.sh

ENV PYTHONUNBUFFERED=1
ENV POSTGRES_HOST=postgres
ENV PYTHONPATH=/app:/app/backend

EXPOSE 8000

ENTRYPOINT ["/app/backend/entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
