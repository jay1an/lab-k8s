# Candidate runtime image (review material). Build context is produced by
# build-pack.py: bin/, providers/, terraformrc, SHA256SUMS, manifest.json.
FROM public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42

COPY SHA256SUMS /usr/local/share/lab-runtime/SHA256SUMS
COPY manifest.json /usr/local/share/lab-runtime/manifest.json
COPY bin/coder /usr/local/share/lab-runtime/bin/coder
COPY bin/terraform /usr/local/share/lab-runtime/bin/terraform
COPY bin/lab-policy-helper /usr/local/share/lab-runtime/bin/lab-policy-helper
COPY providers/ /opt/lab/runtime/providers/
COPY terraformrc /opt/lab/runtime/terraformrc

RUN cd /usr/local/share/lab-runtime && \
    grep -E '  (bin/coder|bin/terraform|bin/lab-policy-helper)$' SHA256SUMS | sha256sum -c - && \
    chmod 0755 bin/coder bin/terraform bin/lab-policy-helper && \
    ln -s /usr/local/share/lab-runtime/bin/coder /usr/local/bin/coder && \
    ln -s /usr/local/share/lab-runtime/bin/lab-policy-helper /usr/local/bin/lab-policy-helper && \
    chmod -R a+rX /opt/lab/runtime

ENV PATH="/usr/local/bin:${PATH}" \
    TF_CLI_CONFIG_FILE=/opt/lab/runtime/terraformrc \
    HOME=/home/coder \
    XDG_CACHE_HOME=/home/coder/.cache \
    XDG_CONFIG_HOME=/home/coder/.config

RUN install -d -o 1000 -g 1000 /home/coder /home/coder/.cache /home/coder/.config
USER 1000:1000
WORKDIR /home/coder
ENTRYPOINT ["/usr/local/bin/coder"]
