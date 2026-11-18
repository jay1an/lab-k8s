# 原W1继续：把镜像配方做成可实际启动的产物

继续原工作树/分支，合入中央review tag，读 `COORDINATOR-R15.md`。只改既有 `deploy/workspace-images/`、`deploy/image-registry/` 和报告；不动Home或其他worker目录。GPU两系列仍可标待联合，但优先把cpu-dev真正做成，不能只报告verify.py通过。

统筹直接检查了缓存OCI（没有重新下载）：

- `/home/jay1an/coder/snapshot-2026-11-13/assets/coder-web-ide/vscode-web.oci.tar` manifest正是缓存8b4e536d…04bab；系统Debian13.7，Python3.13来源，不是你versions.json的Ubuntu24.04/Python3.12。
- 实际entrypoint是 `/usr/bin/tini -g -- /usr/local/bin/lab-workspace`，没有你Dockerfile指定的 `/usr/local/bin/lab-workspace-entrypoint`。
- 没有系统路径node/npm/jupyter/code-server；code-server实际在 `/opt/code-server/bin/code-server`，基础镜像不自带Jupyter。你RUN npm install在装npm之前就会失败，smoke里的command-v也无法证明工具存在。
- FROM没有固定到已知本地底座；Dockerfile既无COPY缓存也无 `--offline`，三次npm install会联网并绕过5MB/s约束。不能用verify.py搜不到curl就声称离线。
- smoke中claude/dsh `|| true`吞掉失败；沒有真实NFS/Codex状态布局实现或锁测试。

可直接复用的本地工件：上述VS Code OCI，`assets/coder-notebooks/jupyterlab.oci.tar`（/opt/jupyterlab，Python3.13，模板用python -m启动），`/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64.tar.xz`。源码 `snapshot-2026-11-13/source/images/workspace/cpu/Dockerfile` 与当前assemble-jupyterlab.py可参考。先查Node版本是否满足固定Agent依赖，不能凭空假设。无需root导出节点缓存或再下载大底座。

修成实际离线build入口：固定已有base、显式装入Node/npm/Jupyter/CLI完整依赖闭包与正确入口/符号链接，版本目录与metadata一致，最终非root USER；构建禁网络且缺离线依赖明确失败，运行不下载。Agent包如需下载，继续唯一下载者+中央target/image-download.lock+Mac10.0.0.180:7890合计≤5,000,000B/s；平台子包和install scripts也必须受限，不能npm在线安装不设总限速。允许普通用户隔离Buildah/用户态构建，不用root、宿主socket或Pod提权。

交实际cpu-dev本地OCI与启动结果（若环境硬限制确实阻塞，给具体可复现原因，不能把错误配方称ready）。用UID10000/10001、空挂Home、只读根、网络关闭检查Python/venv、两个IDE、codex/claude/dsh真正--version或--help，错误不吞；真实证据与未运行GPU测试分别写。Codex NFS状态/SQLite/daemon策略至少有实现和本地针对性验证，真实跨节点锁由统筹后验。

Registry不是本轮CPU的前置，可以继续作为待联合方案，但现有清单缺Namespace/Service，htpasswd本身没有实现README声称的节点只读/管理员可写隔离。补完整最小清单和真正的读写控制方案（受控反向代理或token授权二选一），或明确当前尚未实现，不伪称已有角色权限。别引重型平台，不实际落地/改网关/节点CA。修metadata标称显存与实际可见显存含义，和W2目录保持一致。

报告 `docs/reports/W1-R15F.md`，写实际构建/启动/下载结果，不跑整包SHA，不改旧预算/数据。
