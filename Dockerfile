FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PEDIDOS_HOST=0.0.0.0 \
    PEDIDOS_PORT=9000 \
    PEDIDOS_DB_PATH=/data/pedidos.sqlite3

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src/ ./src/

RUN python -m pip install --no-cache-dir .

RUN mkdir -p /data && chown 10001:10001 /data

USER 10001:10001

EXPOSE 9000

CMD ["pedidos", "servidor"]