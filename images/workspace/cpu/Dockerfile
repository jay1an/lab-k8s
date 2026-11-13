FROM docker.io/library/debian@sha256:7378260c0a098d27ac206225db5e7d92b8c7c84ea7afccc86eeb513756bbd392

# BuildKit supplies TARGETARCH. This base manifest is specifically Linux amd64.
ARG TARGETARCH
RUN test "$TARGETARCH" = amd64 && test "$(dpkg --print-architecture)" = amd64

# Frozen, signed APT repositories. Historical Valid-Until is disabled, signatures
# and package hashes remain mandatory. HTTP bootstraps the initially CA-less base.
RUN rm -f /etc/apt/sources.list /etc/apt/sources.list.d/* \
    && printf '%s\n' \
      'Types: deb' \
      'URIs: http://snapshot.debian.org/archive/debian/20261108T000000Z/' \
      'Suites: trixie' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg' \
      'Check-Valid-Until: no' \
      '' \
      'Types: deb' \
      'URIs: http://snapshot.debian.org/archive/debian-security/20261108T000000Z/' \
      'Suites: trixie-security' \
      'Components: main' \
      'Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg' \
      'Check-Valid-Until: no' > /etc/apt/sources.list.d/snapshot.sources \
    && printf '#!/bin/sh\nexit 101\n' > /usr/sbin/policy-rc.d \
    && chmod 0755 /usr/sbin/policy-rc.d \
    && apt-get update \
    && printf '%s\n' \
      '0584fba32e13e0ab8285fb16c27adea1ec03a73669c18702821094fd6ca86675  /var/lib/apt/lists/snapshot.debian.org_archive_debian_20261108T000000Z_dists_trixie_InRelease' \
      'fa9db169adac7380297ee3cf1ba5f7741ffe6e7a2505f33bfb2b84b7003e8d6b  /var/lib/apt/lists/snapshot.debian.org_archive_debian-security_20261108T000000Z_dists_trixie-security_InRelease' \
      | sha256sum -c - \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
      bash ca-certificates curl git gzip libgcc-s1 libnss-wrapper libstdc++6 \
      openssh-client openssh-server procps python3 python3-pip python3-venv \
      tar tini unzip xz-utils zlib1g \
    && rm -rf /var/lib/apt/lists/* \
    && rm -f /etc/ssh/ssh_host_* \
    && find / -xdev -type f \( -perm -4000 -o -perm -2000 \) -exec chmod a-s '{}' + \
    && test -f /usr/lib/x86_64-linux-gnu/libnss_wrapper.so \
    && ln -s /usr/lib/x86_64-linux-gnu/libnss_wrapper.so /usr/local/lib/libnss_wrapper.so \
    && install -d -m 0755 /run/sshd /run/lab-workspace \
      /etc/lab-workspace/hostkeys /etc/lab-workspace/authorized-keys \
      /usr/local/lib/lab-workspace /usr/local/share/lab-workspace \
    && install -d -m 0555 /home/dev /scratch /datasets /models \
    && dpkg-query -W > /usr/local/share/lab-workspace/packages.txt

COPY cpu/runtime.py /usr/local/lib/lab-workspace/runtime.py
COPY cpu/sshd_config.in /usr/local/share/lab-workspace/sshd_config.in
COPY cpu/lab-workspace /usr/local/bin/lab-workspace
COPY cpu/lab-workspace-shell /usr/local/bin/lab-workspace-shell
COPY sources.lock.json /usr/local/share/lab-workspace/sources.lock.json
RUN chmod 0755 /usr/local/bin/lab-workspace /usr/local/bin/lab-workspace-shell \
    && chmod 0644 /usr/local/lib/lab-workspace/runtime.py \
    && python3 -c 'import ast; ast.parse(open("/usr/local/lib/lab-workspace/runtime.py").read())'

LABEL org.opencontainers.image.title="Lab CPU workspace" \
      io.lab-resource-portal.workspace-contract="cpu-v1"
ENV HOME=/home/dev USER=dev LOGNAME=dev LANG=C.UTF-8
# Controller must override both numeric IDs to the authenticated owner's IDs.
USER 10000:10000
WORKDIR /home/dev
EXPOSE 2222
ENTRYPOINT ["/usr/bin/tini", "-g", "--", "/usr/local/bin/lab-workspace"]
