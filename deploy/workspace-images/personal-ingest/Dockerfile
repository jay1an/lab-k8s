# Build-only review image for the W3 R57 personal artifact service. No image is
# built or published by this repository. Pin the base and built digests.
FROM python:3.13-slim@sha256:REPLACE_WITH_VERIFIED_DIGEST
ENV PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY service.py imagecheck.py registry.py /app/
USER 10001:10001
ENTRYPOINT ["python3", "/app/service.py"]
