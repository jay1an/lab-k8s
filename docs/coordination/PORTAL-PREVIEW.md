# 第一版 Portal 界面预览

这是 W4 第一版的合成数据预览。页面有黄色 Preview 横幅，按钮仅改变当前页面的演示状态，不会开工作区、批准真实权限或创建个人卷。用于与用户验收布局、文案和操作步骤；全流程验收结果见 `docs/reports/COORDINATOR-R3.md`。

统筹从 `/home/jay1an/coder/development/web/lab-portal` 构建，普通用户预览监听 **127.0.0.1:4174**。没有改网关或向局域网开放。4173 是 worker 原预览，统筹未停止它。

## 用户浏览器访问

若浏览器不在 lab-control-01 上，在自己的电脑保持以下 SSH 转发运行（使用现有 SSH 配置）：

```sh
ssh -N -L 4174:127.0.0.1:4174 jay1an@lab-control-01
```

然后打开：

- 成员首页：`http://127.0.0.1:4174/lab/?mode=fixture&persona=basic`
- 管理审批：`http://127.0.0.1:4174/lab/admin/approvals?mode=fixture&persona=admin`
- 新用户尚未开通存储：`http://127.0.0.1:4174/lab/?mode=fixture&persona=onboarding`
- 高级成员：`http://127.0.0.1:4174/lab/?mode=fixture&persona=advanced`

如已有 SSH 别名或不同端口，使用现有连接参数。若本机 4174 被占用，可以把 `-L` 的第一个端口改为 4175，浏览器也相应改为 4175。

已知预览限制：在页面内导航后 URL 可能丢失 mode/persona，刷新会进入正常接口模式并显示错误；需要重开完整预览 URL。已交 W4 修订，不能通过正式模式失败后回退假数据解决。

## 截图

- 成员首页：`web/lab-portal/screenshots/01-overview-basic.png`
- 管理审批：`web/lab-portal/screenshots/09-admin-approvals.png`
- 存储页：`web/lab-portal/screenshots/08-storage.png`
- 接口不可用：`web/lab-portal/screenshots/13-api-unavailable.png`

截图为 R3 worker 构建的 fixture，页面方向与统筹复建一致。统筹已列出需改文案：Home Ready 不能代表所有启动条件满足，普通用户界面不需展示后端实现说明，Scratch 未启用与 0 额度要区分。

## 重启预览

```sh
cd /home/jay1an/coder/development/web/lab-portal
export PATH=/home/jay1an/coder/tools/node/node-v22.20.0-linux-x64/bin:$PATH
npm ci --offline --no-audit --no-fund
npm run check
npm run preview -- --port 4174 --strictPort
```

进程仅为用户态预览，可停止/重启，不创建系统服务。正式入口、Cookie 登录、网关路由和集群候选部署仍待联合验收。
