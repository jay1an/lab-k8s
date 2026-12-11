# R42 统筹复审与返工提示词

复审基线中央 `f1ec488`，目标提交 W1 `bfaaa78`、W2 `5584a70`、W3 `b2fede6` 与报告 `183de11`。三组改动在本机临时目录可依次应用。现场仅执行只读核对和服务端 dry-run。证据在 `/home/jay1an/coder/development/target/review-r42.YT6JQfG8/`。W2 的 Coder 补丁通过现网服务端 dry-run，Keycloak 当前两个 client attributes 与补丁覆盖的字段一致。W1、W3 下面的修订并行，W5 等统筹冻结合流版本。

## 发给 W1 · 网关失败回退与证书退役顺序

沿用 `/home/jay1an/coder/worktrees/w1-platform-storage`，从 `bfaaa78` 继续。只修 `deploy/platform/legacy-gateway/` 和 W1 报告。准备与验证在本地，真实 Caddy、DNS、systemd、证书和 NAS 由统筹现场执行。参考现有 `scripts/operations/lab-domain-stage2.py` 的生效目录、权限、配置校验、原子切换和恢复方式。

- 当前四个单测通过。统筹在临时目录模拟新入口返回 503，日志说 rolling back，但活动 symlink 停在新目录，且只重启了一次。`SystemExit` 跳过 `except Exception`，成功 `link.replace` 后原临时 link 也已不存在。切换失败时重新建立指向旧 release 的原子 link，恢复 `/etc/hosts`，确认服务重启成功，并确认原路由可用。覆盖重启失败、新入口检查失败、写 hosts 失败，包含相应回退。旧、新华路径用现网实际 `/lab/`、OIDC discovery 和应用通配符区分验收，避免仅凭 Coder 根路径 HTTP 状态判定。
- 网关 systemd 以 `lab-portal-gateway:lab-portal-gateway` 运行。现有 stage 没有为该用户设置可遍历的组及可读配置，也未先执行 Caddy validate。参照线上 release 权限，在验证完成后再切换。旧专属匹配清理后不遗留 `host: []` 或 `sni: []` 的路由分支，混合匹配中的新域名、其他站点及监听配置应保持。
- 把旧 TLS `load_files` 的移除、旧入口停用、证书归档拆成能按顺序运行的阶段。当前 Caddy 渲染保留旧证书引用，`retire-cert` 又先要求旧路由和 hosts 标记存在，导致按说明停用后无法走到归档。明确旧证书、私钥和专属规则的白名单，测试新公开证书与非本轮站点共享证书均保留。列出实际 DNS 来源和三个节点上已停用的 179 兼容 unit 文件如何退休，保留当前两个 NAS 备份目标及已迁档案。

交修订提交与 `W1-R42.md`。复跑 `python3 -m unittest -v test_legacy_gateway` 和新增的失败回退／先后顺序用例，说明用的 Caddy 文件来源及哪些项等待现场。独立失败证据见 `w1-coordinator-repros.log`。不在本轮执行 sudo 或现场切换。

## 发给 W3 · 保留真实活动模板的配置

沿用 `/home/jay1an/coder/worktrees/w3-round6-joint`，从 `b2fede6`、`183de11` 继续。只修 R42 模板产物、迁移操作单和 W3 报告。统筹使用现网 Coder 只读 token 查询活动版本的 `/variables` 和 `/rich-parameters`，再对照真实新 tar 的 `pilot.tfvars`。证据 `live-active-templates.json`、`w3-live-package-comparison.log`。当前离线 `terraform validate`、域名模拟 2/2、打包与 release gate 测试都通过，但未比对这些业务字段。

- `lab-cpu-small` 活动版本 `9d821070-0147-4519-b58e-527049e8a7cd` 有 `cpu-dev-diagnostics-r26` 和 `cpu-vscode-web-v4-145-2` 两个环境，默认 diagnostics，`r22a`、`r22b` 都有 `/models`、`/datasets`。现有新包没带环境目录、默认环境或 NAS 绑定。保留现网的环境／镜像和按 owner 的 NAS 绑定，连同环境对应功能，验证两个 CPU 镜像均可使用系统 CA。
- `lab-gpu-t4` 活动版本 `f2a85a93-8470-45fc-b038-b0ac1d83bcec` 的 GPU 卡数选项为 `0/1/2`，现有新包上限变为 1；同时只保留了 `r22a` NAS 绑定。保留 `0/1/2` 和两名成员的绑定。对照全部现行变量、rich parameters 及实际模板正文，除新 Coder 主机、旧 CA 清理等本次接入项外，保留其他行为。新 build 是否继续使用原 CPU 规格、镜像和个人盘也要靠真实基线比对。
- `release/validate_release.py` 当前默认读取示例映射，运行 `--template lab-cpu-small --version 11111111-1111-4111-8111-111111111111 --host coder.lab.apple1ab.site` 返回 OK。真实释放流程必须显式使用可核验的实际模板及版本对应关系，示例输入不能作为放行证据。记录调用链如何把实际新版本登记给现有 Policy。模板上传时明确怎样把经过比较的变量实际传给 Coder。
- 加入从现网基线到最终 tar 的差异检查，验证新域和无私有 CA 的同时，校验两模板保留环境、GPU 数量、Public NAS 声明和可用用户。用明确支持的 Coder 命令和原工作区 ID 描述先上新模板、再于窗口迁移 `blush-mollusk-13`。已停止旧版本启动路径单列，由统筹排期处理。

交修订提交与 `W3-R42.md`，说明判据、命令、通过/待现场以及模板归档。测试使用已有离线工具链，保持现有账号、工作区与集群状态。
