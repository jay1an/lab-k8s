# cpu-dev: recipe only, NOT built in this round.
# Offline build: npm packages are pre-fetched by the single 5 MB/s egress plan.
FROM lab.local/workspace-cpu-vscode-web
ARG CODE_SERVER_VERSION=4.145.2
ARG CODEX_VERSION=0.170.0
ARG CLAUDE_VERSION=2.1.327
ARG DSH_VERSION=0.2.2-rc.1
USER root
RUN set -eu; \
    install -d -m 0755 /opt/lab-tools/codex /opt/lab-tools/claude /opt/lab-tools/dsh; \
    npm install --global --prefix /opt/lab-tools/codex "@openai/codex@${CODEX_VERSION}"; \
    npm install --global --prefix /opt/lab-tools/claude "@anthropic-ai/claude-code@${CLAUDE_VERSION}"; \
    npm install --global --prefix /opt/lab-tools/dsh "@deepseek-ai/dsh@${DSH_VERSION}"; \
    for tool in codex claude dsh; do ln -sf "/opt/lab-tools/$tool/bin/$tool" "/usr/local/bin/$tool"; done; \
    printf 'DISABLE_AUTOUPDATER=1\nDISABLE_UPDATES=1\n' > /opt/lab-tools/agent-env; \
    chmod -R a-w /opt/lab-tools
ENV PATH=/usr/local/bin:/opt/lab-tools/bin:$PATH \
    DISABLE_AUTOUPDATER=1 \
    DISABLE_UPDATES=1 \
    HOME=/home/dev
# Arbitrary assigned UID/GID: use the runtime-provided nss_wrapper entrypoint
# from the cached base; never modify system identity files or the system root.
ENTRYPOINT ["/usr/local/bin/lab-workspace-entrypoint"]
CMD ["bash", "-lc", "sleep infinity"]
