# Build and pin the resulting digest; REPLACE_WITH_VERIFIED_DIGEST must never
# reach a cluster. The service has no third-party Python dependencies.
FROM python:3.13-slim@sha256:REPLACE_WITH_VERIFIED_DIGEST
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY service.py /app/service.py
USER 10001:10001
ENTRYPOINT ["python3", "/app/service.py"]
