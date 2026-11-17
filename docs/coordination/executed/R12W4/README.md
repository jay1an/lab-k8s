# R12W4：导航与无 GPU 按钮已上线

2026-11-17，新加坡时间。W4 `e9bd3aa`/`8646d43` 已合为中央 `5ccee75`/`fe22521`。

## 当前运行

- Portal 新正式构建由 `lab-portal-candidate/lab-portal-static-r12w4` 提供，`portal-deployment.patch.json` 已执行。原 Nginx 镜像与身份 JSON 不变；无 GPU 控制节点不再有逐卡展开按钮。实际浏览器 7 项通过，包含四卡/fresh/登录退出。
- 用户已在控制节点终端执行固定包 `target/review-r12w4/host-bundle/host_step.py --execute`。`/etc/lab-portal` 当前指向 **`/opt/lab-portal/releases/lab-candidate-nav-r12w4-fe22521`**；此前为 `lab-candidate-a1-68d115ec-oidc-source-v1`。
- 新增3条候选 GET/HEAD 静态资源路由：两个旧入口映射和已有新资源文件服务。沿用原来源 ACL、证书、官方 HTML、API/身份/WebSocket 代理。没有使用 W4 的 Node 全路径代理，也没有修改后端权限/许可证或替换 Go 二进制。
- 884个生产静态文件共约38MB，不含 sourcemap；保存在新 gateway release 的 `site/assets`。这里只留操作源与实际 map，不将编译产物复制进 Git。
- 两个旧入口现响应正确补丁内容及 `Cache-Control: no-store`。已有浏览器可能已缓存旧哈希文件，需要在Coder工作区页强制刷新一次（Chrome/Edge：⌘⇧R）；不要重用旧 OIDC callback 地址。

## 实际验收

- 相关组件8项/类型检查/正式构建通过；固定源码 patch dry-run 三处通过。
- 新界面配真实后端的隔离静态联调10项通过。
- 本机真实 Caddy9项通过：两入口、chunk、HEAD、未知资源回退、Cookie/CSRF、原来源限制、WebSocket握手及双向字节。此项不是实际工作区终端验收。
- **上线后实际HTTPS浏览器10项通过，无资源拦截或TLS绕过**：真实OIDC、桌面返回链接/无Agents、点击回门户、三个聊天路径回工作区、手机菜单、控制节点无GPU展开按钮、完整退出。

证据在中央 `target/review-r12w4/`：`coder-ui-live-browser.json`、`coder-navbar-live.png`、`coder-mobile-menu-live.png`、`gpu-browser.json`、`static-route-tests.json`；主机记录 `host-bundle/host-executed.json`。Portal1/1Ready，GPU采集仍2/2Ready。

## 回退

只撤本次 Coder 静态路由（保留所有数据与静态文件）：

```bash
sudo python3 /home/jay1an/coder/development/target/review-r12w4/host-bundle/host_step.py --rollback
```

这会恢复上一版 OIDC-source gateway，短暂重启入口。**若要撤整个A1入口，须先执行本UI回退，再使用A1的 `host_oidc_sources.py --rollback`；不能直接对新的nav release运行旧A1脚本。** 本段是回退说明，不是要求自动执行。

Portal的独立回退依据 `target/review-r12w4/portal-deployment-before.json`，只恢复其 `portal-site` volume来源及本次注解，不删Namespace/ConfigMap/PVC或恢复旧演示。升级官方Coder时需要重新构建固定版本前端并更新旧/新入口map，不能沿用本次hash映射。

W4本轮关闭，四worker均暂不派新任务。AI隐藏仅调整界面，未撤销后端chat权限；工作区Agent代码未改，真实PTY/Jupyter/VS Code/SSH与Home/准入/模板/训练工作区仍待后续阶段。
