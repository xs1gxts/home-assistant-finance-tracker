FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends openssl ca-certificates && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir --only-binary=:all: sqlcipher3==0.7.0
WORKDIR /app
COPY app/ /app/
COPY tests/test_encrypted_storage.py /tmp/test_encrypted_storage.py
COPY tests/test_openfeed_live.py /tmp/test_openfeed_live.py
RUN PYTHONPATH=/app python /tmp/test_encrypted_storage.py && rm /tmp/test_encrypted_storage.py
RUN PYTHONPATH=/app python /tmp/test_openfeed_live.py && rm /tmp/test_openfeed_live.py
COPY tests/test_quote_feed.py /tmp/test_quote_feed.py
RUN PYTHONPATH=/app python /tmp/test_quote_feed.py && rm /tmp/test_quote_feed.py
COPY tests/test_super_valuation.py /tmp/test_super_valuation.py
RUN PYTHONPATH=/app python /tmp/test_super_valuation.py && rm /tmp/test_super_valuation.py
CMD ["python", "server.py"]
