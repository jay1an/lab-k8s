# R13F：门户已上线，Home/模板执行入口仍需补修

2026-11-17，新加坡时间。沿用原 worker；W1 d3ea3ad→5716641，W3 905feab→2858d68，W4 9822f72/49d15e9→15e3ccd/63953dc。没有新增 worker。

## W4 通过并上线

中央类型检查通过，5 文件 8 项目标测试通过（含原真实 App 保留表单回归、保存后显示归一化值、Home 状态/轮询）。正式生产构建与配置门禁通过，没有演示数据。

已创建 `lab-portal-candidate/lab-portal-static-r13f-63953dc`，仅替换 Portal Deployment 的 `portal-site` 静态来源与版本注解；复用原 Nginx 镜像和 `lab-portal-identity` 单文件配置。没有 root、网关/认证后端/预算/存储/模板写入。

实际 HTTPS 浏览器 **9 项通过**，没有请求拦截或 TLS 绕过：新生产资源已提供；真实管理员 OIDC；后台刷新保留同一个编辑节点和未保存文字；24CPU/64GiB/100GiB 预算保持；Home 配置中自动读取真实接口且不假报完成；四卡采集 fresh；无 JS 页面错误；完整退出。未点击保存或配置 Home，没有修改用户资料/预算/任务。截图已目视检查。

部署后五应用均 1/1，GPU collector 2/2。证据 `target/review-r13f/portal-browser.json`、`admin-draft-after-refresh.png`、`storage-provisioning.png`、`post-deploy-health.json`。W4 本轮关闭；有界轮询不等于存储执行器已经运行。

## W1 仍未通过：真实安装布局不能启动

模块 40 项仍通过，executor 已允许必要 TCP、内部回环转发方向可用，socat/kubectl 在现场存在。剩余问题是安装产物：

- 安装器创建 `/opt/lab-storage/current`，unit、helper 与文档却使用 `/opt/lab-storage/releases/current`，不存在该软链。
- 安装器将共享脚本复制成 `scripts-storage`，但 `lab_storage/compat.py` 需要 `LAB_STORAGE_REPO/scripts/storage`；没有随包 wrapper 设置正确根。按交付 copy 布局在临时目录运行 `lab-storagectl --help`（清除继承变量、包外 cwd）直接报 `storage contract not found`，不是 root 或 Secret 的问题。

仅修实际包与启动路径；无需重写 runner 或重复旧测试矩阵。已有 R9E 包内 wrapper 可参考，不重打 R9 全包。

## W3 部分通过，发布仍不符合输入

已确认 CPU 默认表达式改为 0GPU/2CPU/4GiB、Home 配额改为 1PVC/100Gi、公共卷可关闭；缓存继续复用。

但完整成功的回环协议对照捕获到：

- `--var-file` 只用于打印，真正 `templateversions` 请求仅有 `lab_policy_helper`。CPU/内存/节点/镜像/公共 CA/可信 Home 映射均没有从选定输入传入；必填变量也会缺失。
- `allowed_member_roles` 只是本地配置字段，没有被 publisher 转成 ACL；创建模板请求仅 name/version，没有 `disable_everyone_group_access`，也没有 ACL 写入。`--members` 不参与执行，不能宣称已限制成员。当前协议对照返回成功，正好暴露这个假绿。
- 新 CPU profile 设 `gpu_pool=cpu`，模板 validation 只允许 gpu-standard/gpu-premium。实际 console 虽 exit 0，**stderr 报 Invalid value / Unsupported GPU pool**；不能只取表达式输出而忽略校验。
- CA 被设为可选挂载，但 `/bin/sh -ec` 启动脚本仍无条件 cat `/etc/coder-ca/ca.pem`，缺 CA 时退出。私有候选 CA 要真实传递并验证。
- 模板新增固定 namespace 名 `coder-ca` ConfigMap，由每工作区 Terraform 创建；现有 `lab-runtime-provisioner` 没有 configmaps 权限。同 owner 第二个 workspace 也会争用该固定对象。应在 namespace/bootstrap 管理公开 CA，或用独立工作区方案，不为此扩大 provisioner 权限。

导入器还缺显式 CA 输入；联合步骤应把额度投影实际排到创建前，并删除“cache 已有但仍待导入”的矛盾表述。没有现场发布模板或启用 Runtime。

## 复现与下一步

`python3 scripts/review/r13f-entry-probes.py --out target/review-r13f`：**1 通过 / 5 失败**，仅合成 token、临时安装树、回环协议，无 root/真实 API 写。保存 `entry-results.json`、`installed-help.log`、`publisher-requests.json`。该安装树复现针对本轮安装布局；后续必须以修正后的真实打包入口输出复验，不能只在源码目录测导入。

Terraform 证据 `target/review-r13f/terraform/cpu-profile-console.log`。只给原 W1/W3 的 R13G 提示词，W2/W4 暂停，不新开 worker，不做例行整包 SHA。Home 仍未 READY，已有任务/预算和全部数据保留。

实际前端接入及回退见 [执行记录](../coordination/executed/R13F/README.md)。
