# Context layout: bin/collector + this Dockerfile
#   CGO_ENABLED=0 go -C services/lab-resources build -trimpath -o <ctx>/bin/collector ./collector
FROM public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42
COPY bin/collector /usr/local/bin/gpu-collector
RUN chmod 0755 /usr/local/bin/gpu-collector
USER 65532:65532
ENTRYPOINT ["/usr/local/bin/gpu-collector"]
