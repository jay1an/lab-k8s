# Rebuildable Coder runtime image (review material).
#
# The build context is produced by build-pack.py: bin/coder, bin/terraform,
# providers/, SHA256SUMS, manifest.json and terraformrc. Pin the base image by
# digest and reuse an image that already exists in the node cache; the pilot
# currently uses this glibc-based image because the Coder and Terraform binaries
# are dynamically linked.
FROM public.ecr.aws/docker/library/postgres@sha256:e3d24f6906d0760bf4da0dae872415391ededefad23fd471c47dc53b0ddf3c42

COPY SHA256SUMS /usr/local/share/lab-runtime/SHA256SUMS
COPY manifest.json /usr/local/share/lab-runtime/manifest.json
COPY bin/coder /usr/local/bin/coder
COPY bin/terraform /usr/local/bin/terraform
COPY providers/ /opt/terraform-providers/
COPY terraformrc /etc/lab-runtime/terraformrc

# Verify the payload again inside the image; a broken layer must fail the build.
RUN cd /usr/local/share/lab-runtime && \
    grep -E '  (bin/coder|bin/terraform)$' SHA256SUMS | sha256sum -c - && \
    chmod 0755 /usr/local/bin/coder /usr/local/bin/terraform && \
    chmod -R a+rX /opt/terraform-providers /etc/lab-runtime

ENV PATH="/usr/local/bin:${PATH}" \
    TF_CLI_CONFIG_FILE=/etc/lab-runtime/terraformrc \
    HOME=/home/coder \
    XDG_CACHE_HOME=/home/coder/.cache \
    XDG_CONFIG_HOME=/home/coder/.config

RUN install -d -o 1000 -g 1000 /home/coder /home/coder/.cache /home/coder/.config

USER 1000:1000
WORKDIR /home/coder
ENTRYPOINT ["/usr/local/bin/coder"]
