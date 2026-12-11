# 发给 W5 · 旧域与旧地址退役联合验收

使用现有 W5 工作目录。**固定验收版本 `b18b35646f4b8e975b48034d26fb8be635aaef1a`**，中央 `/home/jay1an/coder/development`。只验这个产品版本。它包含 W1 `52dfa68`、W2 `5584a70`、W3 `5c13892` 对应改动及报告。先核对提交，独立复跑本地隔离用例，再审核现场计划。真实集群写入、宿主机 sudo、工作区启停、证书和 DNS 切换由统筹和用户在联合窗口执行。

统筹证据和模板归档在 `target/review-r42f.GYUaGqlH/`，`SOURCE_REF` 已固定。`w1-independent.log` 覆盖重启失败、HTTP 503、hosts 写失败、旧专属路由淘汰和证书对归档。`w3-live-archive-comparison.json` 使用现网 Coder 变量与重新构建的实际 `pilot.tfvars` 比较，两套模板各 23 个字段，除预定域名与 CA 变更外一致。W2 Coder 补丁已通过现网服务端 dry-run。以上都还没有经过现场切换。

1. 核对 W3 两份实际模板产物。新域名解析、系统证书链及 Agent 下载／连接应能脱离旧 hosts 和私有 CA。两个模板 ID、参数、镜像、资源准入、Home PVC、NAS 权限与已核验现场基线一致。旧版本的现有工作区启停与回退路径要能解释。确认 `r22a/blush-mollusk-13` 的换版流程只针对该工作区、先完成停止和预留释放，保留原个人盘及现有文件。
2. 核对 W2 与 W1 连起来能走完公开域登录、退出、重新登录、网页终端执行命令以及 IDE 打开工作区。现场验证需实际登录和开连接。单独记录浏览器 VS Code 与桌面 VS Code，记录实际执行身份、所在网络、工作区和观测结果。用 LAN 与至少一个获授权的校外 VPN 客户端验证新域证书链和应用域。区分模拟与现场结果。
3. 核对退役抑制条件。只要仍有活动模板、运行中 Pod、旧版启动路径或其他证书消费者需要旧入口，就保留该入口。旧 NAS 地址也要确认无实际依赖。新域检查通过后，为统筹给出是否可执行的验收结论。由统筹依次撤除旧回调、旧路由与 DNS，再处理无引用的私有信任和证书。关闭后重测新域 OIDC、终端和 IDE，核对旧入口撤除范围，以及其他 Caddy 站点和两个现行 NAS 备份目标的可用性。
4. 保留 `r22b` 原试点停机历史和「已释放」展示回归。交 `docs/reports/W5-R42.md`，写明固定提交、实际命令、通过/失败/待现场及对应证据。失败项指出触发条件和复现，不代替 worker 修改产品。

### 本次重点复查

- 在合流源码跑 `deploy/platform/legacy-gateway/` 下的 `python3 -m unittest -v test_legacy_gateway`。复用证据目录的 `check-gateway.py` 或独立注入三种失败。确认只丢弃旧域专属 matcher 和 handler，原有新域、无关路由及 TLS 策略保留。实际 Caddy JSON 由统筹在现场获取后核对完整 diff，并用固定网关地址复验新域、旧 Coder、旧 IdP 和旧应用域。证书阶段核对实际 `load_files` 的旧绝对路径和对应 `candidate.key`，确认只有退役证书条目被移除，归档包含 `.crt` 和 `.key`，源在回退窗口保留。
- 在 `deploy/candidate-artifacts/r42-domain-templates/` 用现有 provider mirror 跑 `terraform validate`、`terraform test -filter=tests/domain.tftest.hcl`、`python3 tests/test_package.py`、`python3 tests/test_live_parity.py` 和 `python3 tests/test_release_gate.py`。从实际打包的 `pilot.tfvars` 核对 CPU 两个环境及 JupyterLab 开关，T4 `0/1/2` 卡和 `lab.example/pool` 选择，两账号 `/models`、`/datasets` 权限，检查示例版本不能通过发布校验。核对正式 Coder 版本导入命令会传入同一份变量，并记录从 Coder 实际新版本 UUID 到 Policy 白名单的步骤。
