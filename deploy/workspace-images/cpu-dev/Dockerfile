# cpu-dev offline image from cached OCI bases; no network at build or runtime.
FROM lab.local/workspace-cpu-vscode-web:code-server-4.145.2
USER root
COPY offline/node/node-v24.22.3-linux-x64.tar.xz /tmp/node.tar.xz
RUN set -eu; mkdir -p /opt/node; tar -xJf /tmp/node.tar.xz -C /opt/node --strip-components=1; \
    ln -sf /opt/node/bin/node /usr/local/bin/node; ln -sf /opt/node/bin/npm /usr/local/bin/npm; rm /tmp/node.tar.xz
COPY offline/agents/ /opt/lab-tools/agents/
RUN set -eu; chmod -R a+rX,a-w /opt/lab-tools/agents; \
    ln -sf /opt/lab-tools/agents/node_modules/.bin/codex /usr/local/bin/codex.real; \
    for tool in claude dsh; do ln -sf "/opt/lab-tools/agents/node_modules/.bin/$tool" "/usr/local/bin/$tool"; done; \
    ln -sf /opt/code-server/bin/code-server /usr/local/bin/code-server; \
    printf '#!/bin/sh\nexec /opt/jupyterlab/bin/python -m jupyterlab "$@"\n' > /usr/local/bin/jupyter; chmod 0755 /usr/local/bin/jupyter; \
    printf "DISABLE_AUTOUPDATER=1\nDISABLE_UPDATES=1\n" > /opt/lab-tools/agent-env
COPY codex-wrapper.sh /usr/local/bin/codex
RUN chmod 0755 /usr/local/bin/codex
COPY --from=lab.local/workspace-jupyterlab:cache /opt/jupyterlab /opt/jupyterlab
ENV PATH=/opt/jupyterlab/bin:/opt/node/bin:/usr/local/bin:$PATH \
    DISABLE_AUTOUPDATER=1 \
    DISABLE_UPDATES=1
USER 1000
# Cached base entrypoint (tini + lab-workspace) is preserved for arbitrary UID/GID.
