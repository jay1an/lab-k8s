# R26 CPU diagnostics environment, based on the accepted cached cpu-dev image.
FROM lab.local/cpu-dev:r15k
USER root
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      iproute2 iputils-ping dnsutils ca-certificates && \
    rm -rf /var/lib/apt/lists/*
USER 1000
