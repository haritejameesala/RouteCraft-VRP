FROM python:3.12-slim AS builder
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake pkg-config && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY web/native ./web/native
COPY include ./include
COPY Source ./Source
RUN cmake -S web/native -B /tmp/routecraft-native -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG" \
    && cmake --build /tmp/routecraft-native --config Release --parallel 2
COPY web/backend/requirements.txt ./requirements.txt
RUN pip install --prefix=/install -r requirements.txt
COPY web/ingestion ./web/ingestion
COPY web/native/python ./web/native/python
RUN pip install --prefix=/install -e ./web/ingestion -e ./web/native/python

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/web/backend \
    ROUTECRAFT_NATIVE_LIBRARY=/usr/local/lib/libroutecraft.so \
    GRAPH_STORAGE_DIR=/tmp/routecraft
RUN apt-get update && apt-get install -y --no-install-recommends osmium-tool libstdc++6 libgomp1 ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=builder /install /usr/local
COPY --from=builder /tmp/routecraft-native/libroutecraft.so /usr/local/lib/libroutecraft.so
WORKDIR /app
COPY web/backend ./web/backend
COPY web/ingestion ./web/ingestion
COPY web/native/python ./web/native/python
COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh && mkdir -p /tmp/routecraft /tmp/routecraft-graphs
EXPOSE 10000
CMD ["/app/start.sh"]
