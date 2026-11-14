# 网页预览与验收

当前可先看**第五轮中文演示**：4185，代码 `worker/w4-round5` 的 R5 交付，资源与工作区全部为合成数据。统筹已实际检查桌面/390px 布局；[功能验收未通过](../reports/COORDINATOR-R5.md)，仍需原四个 worker 按[修订提示词](workers/ROUND5-FIXES.md)补齐，不能将演示按钮当原生连接成功。

在自己的电脑保持普通用户转发：

```sh
ssh -N -L 4185:127.0.0.1:4185 jay1an@lab-control-01
```

- [中文集群资源](http://127.0.0.1:4185/lab/resources?mode=fixture&persona=basic)
- [中文我的工作区](http://127.0.0.1:4185/lab/workspaces?mode=fixture&persona=basic)
- [中文管理员审批](http://127.0.0.1:4185/lab/admin/approvals?mode=fixture&persona=admin)

所有 T4/A100、CPU/内存与节点名称均为演示样例，不代表现网硬件。可先提出布局、字段和中文表述意见；真实接口/资源/终端与 IDE 随后分项验收。root/集群写/上线未执行。

## 第四轮历史预览记录

**本次探测 4182 未响应**，未重启或替换该旧预览。下面保留 R4 当时的操作记录，不能作为当前服务在线或 R5 功能已交付的依据。

当时预览是第四轮合成代码，定位 `coordination-round4-integrated-v1`，核心代码提交 f7d75e7。页面顶部显示 **Review environment**。网页调用真实 Lab API 和独立测试数据库，申请/审批会真实写入这份隔离数据；Coder、工作区和磁盘/显卡仍为模拟，不连接现网。验收证据与限制见 `docs/reports/COORDINATOR-R4.md`。

## 在自己的电脑打开

保持以下普通用户 SSH 转发运行：

```sh
ssh -N -L 4182:127.0.0.1:4182 jay1an@lab-control-01
```

- 成员首页：`http://127.0.0.1:4182/lab/?token=member`
- 管理员审批：`http://127.0.0.1:4182/lab/admin/approvals?token=admin`
- 高级成员：`http://127.0.0.1:4182/lab/?token=advanced`
- 纯界面演示：`http://127.0.0.1:4182/lab/?mode=fixture&persona=basic`
- 未开通存储的界面演示：`http://127.0.0.1:4182/lab/?mode=fixture&persona=onboarding`

`token=member/admin/advanced` 是测试账号选择名，代理会设置该测试环境的 HttpOnly Cookie，再跳转到 live 模式；不是真实凭据。切换角色影响同一浏览器其他标签页，建议按一个角色一个步骤验收。若本机 4182 已被占用，可以把转发第一个端口改为 4183；但 Cookie 写操作的 Origin 必须和测试服务允许的地址一致，换端口前需同步配置，不以放宽 Origin 绕过。

旧 4173/4174/4180 入口仍保留，**本次统一使用 4182**。没有改实验室网关或向局域网开放端口。

## 建议一起检查的流程

1. 成员首页：等级、CPU/GPU 额度、已用/预留/剩余与 Home 状态是否清楚。Scratch 显示未启用，Premium 显示未开放。
2. 成员提交一条标准 GPU 申请，查看详情与进度。相同待办重复提交不会多出一条。
3. 切到管理员审批，检查申请信息，批准或拒绝；自己的申请不能自审批。
4. 切回成员，检查决定、理由和有效授权是否更新；撤回或错误操作有明确反馈。
5. 检查 Storage 的持久/临时说明；Home Ready 只表示存储前提满足，不承诺所有启动条件都满足。
6. 检查窄屏、弹窗、导航和措辞，记录需要调整的位置和操作步骤。

这份数据库已跑过接口自动化，可能已有批准/撤销的测试记录，可以继续新增申请。Home 开通按钮会登记真正任务，但预览没有常驻真实存储执行器，不会在这里自动挂载物理卷；Home Ready 和工作区停止/退账已经在独立自动化环境中用真实服务及明确 fake 基础设施验证。不能用本入口执行现网训练。

试点不同 build/规格变更需先停止并确认释放；运行中无中断换规格不在首期交付内。终端/VS Code/JupyterLab 的真实官方 Coder 连接需要后续候选环境，当前链接不能算连接验收。

## 进程与重启

普通用户 Node 代理 4182、Lab API 18421/18422、fake Coder 18420，全部监听 127.0.0.1。测试库名称在忽略的 `target/review-round4/preview-db-name`，父进程 PID 在 `preview-stack.pid`；只停止/重启这组进程，不影响现网或 worker 旧预览。正式切换前仍需发布/回滚与备份方案。

在停止这组预览后可从项目目录构建并重启（复用该隔离库）：

```sh
cd /home/jay1an/coder/development
export PATH=/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin:/home/jay1an/coder/tools/go/bin:$PATH
go -C services/lab-policy build -o /home/jay1an/coder/development/target/review-round4/lab-policy ./cmd/lab-policy
cd web/lab-portal
VITE_REVIEW_PREVIEW=true npm run build -- --outDir dist-review
review_db=$(cat ../../target/review-round4/preview-db-name)
LAB_POLICY_DATABASE_URL="postgres://labpolicy@127.0.0.1:55432/$review_db?sslmode=disable" \
LAB_POLICY_BIN=/home/jay1an/coder/development/target/review-round4/lab-policy \
FAKE_CODER_PORT=18420 LAB_POLICY_PUBLIC_PORT=18421 LAB_POLICY_INTERNAL_PORT=18422 \
PORTAL_PORT=4182 PORTAL_DIST=dist-review npm run live:stack
```

截图 `web/lab-portal/screenshots/01–21` 是 W4 第四轮交付的界面参考；其中真实 API 截图使用 worker 当时的旧服务版本，不代替当前 f7d75e7 的接口测试证据。现阶段不用 root、系统安装、网关变更或 Kubernetes 写。
