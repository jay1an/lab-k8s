# 新公开证书在现有镜像内的系统 CA 验证

2026-12-11，本地隔离。未修改/导入镜像。

从 LAN 网关取实际证书链：

```sh
openssl s_client -connect 192.168.1.205:443 -servername coder.lab.apple1ab.site \
  -showcerts </dev/null
```

链（实际读取）：

```text
CN = coder.lab.apple1ab.site
C=US, O=Let's Encrypt, CN=YE2
Root YE / ISRG Root X2
SCT / SAN: coder.lab.apple1ab.site, *.apps.lab.apple1ab.site, idp.lab.apple1ab.site
```

将 leaf、中间证书复制到临时 buildah 容器，使用镜像自带的
`/etc/ssl/certs` 验证：

```sh
openssl verify -CApath /etc/ssl/certs -untrusted /tmp/untrusted.pem /tmp/leaf.pem
```

结果：

| 镜像 | 系统 CA 文件 | 结果 |
| --- | --- | --- |
| `lab.local/workspace-cpu-vscode-web:code-server-4.145.2` | Debian trixie，含 ISRG Root X1/X2 | `/tmp/leaf.pem: OK` |
| `lab.local/gpu-dev:r33h` | 含 ISRG Root X1/X2 | `/tmp/leaf.pem: OK` |

因此新版本不挂 `lab-coder-ca`、不设置 `coder_ca_config_map`，使用镜像系统 CA。
实际工作区首次启动仍需现场核对 Agent 下载/注册和 `coder.lab.apple1ab.site` 连接。
