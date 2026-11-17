# Coder 导航输入（W3/W2 应用；W4 不改上游）

## 返回实验室门户（官方支持链接）

固定 v2.38.7 支持 `CODER_SUPPORT_LINKS`（`codersdk.LinkConfig`，
`location: navbar|dropdown`；`site/src/modules/dashboard/Navbar/NavbarView.tsx`
按 `location === "navbar"` 渲染）。推荐：

```sh
CODER_SUPPORT_LINKS="$(cat deploy/lab-portal-candidate/coder-support-links.json)"
```

显示“返回实验室门户”指向 `/lab/`。未部署时页面不会出现该链接。

## 隐藏 AI Agent/Agents 页面

`CODER_AI_GATEWAY_ENABLED=false` **不是** Agents 导航开关；Navbar 的 Agents 链接由
`permissions.createChat` 决定，该权限来自组织默认角色 **`agents-access`**（Coder Agents
User），不是 AI Gateway。

固定版本有效做法（官方文档 `docs/admin/users/organizations.md`）：

- 有 Premium license 时，把组织的默认成员角色中的 `agents-access` 去掉，例如：

  ```sh
  coder organizations edit --org <org> \
    --default-org-member-roles organization-workspace-access
  ```

  也可在 Admin settings → Organizations → Roles → Default Roles 移除
  “Coder Agents User”。移除后普通成员的 `permissions.createChat=false`，Navbar 不显示
  Agents；**Owner 和 Organization Admin 始终保留该能力**（文档明确），普通成员路径不受影响。
- 该项编辑文档标注需要 Premium；且 IdP role sync 不应映射 `agents-access`。
- 验证：以普通成员登录，`/api/v2/authcheck` 的 `createChat=false`，导航无 Agents；
  不要只关闭 `CODER_AI_GATEWAY_ENABLED`。

若当前 license/版本不能编辑默认角色，则没有官方直接开关。最小 UI 提案（需统筹选择，
W4 未实施）：在固定源码 `NavbarView.tsx` 的 `canCreateChat` 判断处增加一个部署注入的
白名单/关闭标志（一处条件），保留工作区 Agent/终端连接不受影响；代价是维护一个上游
补丁并需重建 Coder 镜像，不能靠 DOM 字符串替换。不得为此删除工作区连接 Agent 或绕过许可。

W4 未修改运行中的 Coder，也未应用本文件。
