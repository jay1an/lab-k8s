# Offline build: caller supplies a trusted, already-present base image digest.
# Example:
#   docker build --pull=false --build-arg BASE_IMAGE=registry.local/python@sha256:<64hex> \
#     -t lab.local/lab-exchange-bootstrap:local -f image/Dockerfile .
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
COPY contract.py verify.py bootstrap.py bootstrap_entry.py /opt/lab-exchange-bootstrap/
WORKDIR /opt/lab-exchange-bootstrap
USER 1000:1000
ENTRYPOINT ["python3", "-IB", "/opt/lab-exchange-bootstrap/bootstrap_entry.py"]
