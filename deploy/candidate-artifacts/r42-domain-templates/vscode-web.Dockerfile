FROM lab.local/workspace-cpu@sha256:af8a5a4cc0e6d5d6c258b6483d0d968cc753c3d2e29853760df48ce42bf605b4

USER 0
RUN --mount=type=bind,source=code-server-4.145.2-linux-amd64.tar.gz,target=/tmp/code-server.tar.gz,ro \
    printf '%s  %s\n' 2f6db6c3e8b733dd6b3aeee83532e148b2bae2e392353ba85452d03572348962 /tmp/code-server.tar.gz | sha256sum -c - \
    && mkdir /opt/code-server \
    && tar --extract --gzip --file=/tmp/code-server.tar.gz --strip-components=1 --no-same-owner -C /opt/code-server \
    && test -x /opt/code-server/bin/code-server
USER 10000:10000
