FROM python:3.12-slim AS native-build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential cmake \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . /app
RUN cmake -S web/native -B /tmp/routecraft-native -DCMAKE_BUILD_TYPE=Release \
    && cmake --build /tmp/routecraft-native --config Release --parallel 2

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/web/backend \
    ROUTECRAFT_NATIVE_LIBRARY=/usr/local/lib/libroutecraft.so

RUN apt-get update && apt-get install -y --no-install-recommends \
    osmium-tool libstdc++6 time \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY web/backend /app/web/backend
COPY web/ingestion /app/web/ingestion
COPY web/native/python /app/web/native/python
COPY --from=native-build /tmp/routecraft-native/libroutecraft.so /usr/local/lib/libroutecraft.so

RUN python -m pip install --no-cache-dir -r /app/web/backend/requirements.txt \
    && python -m pip install --no-cache-dir -e /app/web/ingestion -e /app/web/native/python

WORKDIR /app/web/backend
COPY web/backend/entrypoint.sh /usr/local/bin/routecraft-entrypoint
RUN chmod +x /usr/local/bin/routecraft-entrypoint
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/routecraft-entrypoint"]
CMD ["api"]
