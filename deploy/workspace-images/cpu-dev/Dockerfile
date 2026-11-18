# cpu-dev: offline build from the cached VS Code OCI base. NOT built this round.
# Preconditions (see build.sh): base loaded from vscode-web.oci.tar, Node tar and
# the complete npm tarball closure present under offline/; no network at build.
FROM lab.local/workspace-cpu-vscode-web:cache
ARG NODE_VERSION=22.20.0
USER root
COPY offline/node-v22.20.0-linux-x64.tar.xz /tmp/node.tar.xz
RUN set -eu; install -d /opt/node; tar -xJf /tmp/node.tar.xz -C /opt/node --strip-components=1; \
    ln -sf /opt/node/bin/node /usr/local/bin/node; ln -sf /opt/node/bin/npm /usr/local/bin/npm; \
    rm /tmp/node.tar.xz
COPY offline/npm/ /opt/lab-tools/npm-cache/
RUN set -eu; \
    install -d /opt/lab-tools/codex /opt/lab-tools/claude /opt/lab-tools/dsh /opt/lab-tools/jupyterlab; \
    npm install --offline --cache /opt/lab-tools/npm-cache --global --prefix /opt/lab-tools/codex "@openai/codex@0.170.0"; \
    npm install --offline --cache /opt/lab-tools/npm-cache --global --prefix /opt/lab-tools/claude "@anthropic-ai/claude-code@2.1.327"; \
    for tool in codex claude; do ln -sf "/opt/lab-tools/$tool/bin/$tool" "/usr/local/bin/$tool"; done; \
    printf 'DISABLE_AUTOUPDATER=1\nDISABLE_UPDATES=1\n' > /opt/lab-tools/agent-env; chmod -R a-w /opt/lab-tools
COPY offline/jupyterlab.tar /tmp/jupyterlab.tar
RUN tar -xf /tmp/jupyterlab.tar -C /opt && rm /tmp/jupyterlab.tar
ENV PATH=/opt/lab-tools/bin:/opt/node/bin:/usr/local/bin:$PATH \
    DISABLE_AUTOUPDATER=1 \
    DISABLE_UPDATES=1
# The cached base already provides the tini/lab-workspace process and handles
# arbitrary UID/GID; this recipe must not replace or duplicate that startup.
