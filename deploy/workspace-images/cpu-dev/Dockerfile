# cpu-dev: offline build from the local cached OCI base; NOT built this round.
# Preconditions (build.sh): base loaded as :code-server-4.145.2, jupyterlab OCI
# tagged :cache, and offline/ contains Node 24 tar plus the complete agents tree.
FROM lab.local/workspace-cpu-vscode-web:code-server-4.145.2
COPY offline/node/node-v24.22.3-linux-x64.tar.xz /tmp/node.tar.xz
RUN set -eu; install -d /opt/node; tar -xJf /tmp/node.tar.xz -C /opt/node --strip-components=1; \
    ln -sf /opt/node/bin/node /usr/local/bin/node; ln -sf /opt/node/bin/npm /usr/local/bin/npm; rm /tmp/node.tar.xz
COPY offline/agents/ /opt/lab-tools/
RUN set -eu; chmod -R a-w /opt/lab-tools; \
    for tool in codex claude dsh; do ln -sf "/opt/lab-tools/bin/$tool" "/usr/local/bin/$tool"; done; \
    printf 'DISABLE_AUTOUPDATER=1\nDISABLE_UPDATES=1\n' > /opt/lab-tools/agent-env
COPY --from=lab.local/workspace-jupyterlab:cache /opt/jupyterlab /opt/jupyterlab
ENV PATH=/opt/jupyterlab/bin:/opt/node/bin:/usr/local/bin:$PATH \
    DISABLE_AUTOUPDATER=1 \
    DISABLE_UPDATES=1
# Cached base entrypoint (tini + lab-workspace) handles arbitrary UID/GID and is
# intentionally preserved; no second startup script is added.
