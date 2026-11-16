# 原W2：R7隔离身份后端与启动交接

本初稿已交付，统筹发现实际阻塞；当前仅执行[R7F-W2-oidc-lifecycle.md](R7F-W2-oidc-lifecycle.md)，保留原范围，已过部分不返工。

用户已选择采用独立身份服务+官方Coder OIDC，开始准备隔离候选。先读中央
`/home/jay1an/coder/development/docs/coordination/workers/ROUND7-IDENTITY-CANDIDATE.md`，共同字段
和路由以该文件为准，不自行扩展冻结公开API。保全原分支`worker/w2-round6-auth-evidence`，
当前`8599f2a`；不新worker/代理/分支，不强制合并/重写历史。读取中央最新文件即可。

## 本次实现

1. 先完成中央`R6E-W2-C2-FORMAT.md`的一处内嵌v2模板格式小项；旧31项和A/B/C1不重跑。
2. 在自己目录（建议`services/lab-policy/scripts/candidate/`）交可重跑启动器：官方Coder、
   独立Keycloak、随机Coder/Policy PG库与**实际Lab Policy进程**，全部绑定回环，自己的
   config/cache/输出。用已验收helper实现、不要只再交一次OIDC实验后立刻删掉环境。
3. 启动前确定显式public origin，默认`http://127.0.0.1:4290`；它后续由W4监听，Coder自身
   API监听另一个本次端口。将官方access URL、精确callback、Keycloak client/issuer及
   Policy allowed origins接成一致；内部读API用本次coder_api_origin。
4. 预置两个五位合成登录身份，Coder UUID可核验；都可以是Coder普通成员，只有一个通过
   本次Policy独立bootstrap取得Lab管理员。启动服务的Coder owner/管理凭据仅本次合成，
   不当作生产推荐，不让Lab普通用户继承。Lab后台读凭据使用已验证精确RO scopes，
   不能把ALL管理token塞进Portal或普通workspace。
5. Policy连本次随机库、实际Coder会话校验和实际允许来源，不启动Runtime/Storage/Kube
   执行器，不填真实HOME READY或GPU资源来凑页面。现有公开me/CSRF/申请可用部分真实接线，
   缺上游的资源/存储按已有语义未就绪；保持契约和原准入/配额链。
6. 五位密码策略、未知身份不自动建号、稳定sub/管理员控制email沿用实证。只对本次合成
   realm提供预置/重置helper，不新增日常SQL密码写入，不迁移真实旧账号。未知身份拒绝
   不能绕过为自动开通。Keycloak start-dev/H2若复用，仅作为本机候选，不声称生产持久化。
7. 交接文件严格按ROUND7：后端健康后才写backends_ready，给过期时间与可控保留期，
   私有fixture单独0600。给W4/统筹绝对路径、启动/停止命令与来源commit，不贴密码token。
   正常/失败/中断走统一资源清理，CREATE成功才登记；只处理本次归属，清理失败必须非零。

## 输入已存在，不需新下载

- 官方Coder2.38.7：`/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder`
- Keycloak26.8.2/JDK25：`/home/jay1an/coder/development/target/review-round6-joint/auth5-inputs/unpacked/`
- Go：`/home/jay1an/coder/tools/go/bin/go`；Node22：`/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin`
- PG16：`postgres://labpolicy@127.0.0.1:55432`，只创建自己的随机库；PG_BIN/PG_LIB与auth5相同。
- Terraform1.17.1在`/home/jay1an/coder/toolchain/bin`，需要合成模板时用现成`/tmp/tf-mirror`。

只在自己模块编译Lab Policy，使用独立输出；不变更HOME/系统JDK/共享缓存。不需要真实workspace
去证明浏览器登录，不必重复构建C1迁移全部数据；已有证据继续有效。

## 交付

`docs/reports/W2-R7.md`、源码、启动说明和必要测试：实际Lab会话/身份/CSRF接线，环境边界、
精确回调/关闭自动建号、初始化/清理/过期及脱敏。不得以mock Lab API替代实际Policy进程。
普通cookie会话只退出当前设备的语义如实写，IdP动作不自动撤销Coder的边界保留，
本批不冒充已交付跨系统全会话撤销编排。共享helper若不改不重跑旧49/19/7或Go/Portal全套。

W4负责同源本机预览/中文页面和真实浏览器；在报告给出handoff路径后才能做跨方联调，
缺W4阶段不宣称端到端已过。worker之间不自动发消息，交报告由用户/统筹合成。
root/现场禁止项按ROUND7执行，4190、现有Keycloak和全部真实服务保留。
