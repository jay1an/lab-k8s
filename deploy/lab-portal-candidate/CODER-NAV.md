# Coder 导航输入（W3 应用；W4 不改上游）

固定官方 v2.38.7 支持 `CODER_SUPPORT_LINKS`（`codersdk.LinkConfig`，
`location: navbar|dropdown`；导航源码 `site/src/modules/dashboard/Navbar/NavbarView.tsx`
按 `location === "navbar"` 渲染）。推荐：

```sh
CODER_SUPPORT_LINKS="$(cat deploy/lab-portal-candidate/coder-support-links.json)"
```

显示“返回实验室门户”指向 `/lab/`。这是官方配置，不修改 Coder 源码。

AI Agent/聊天页面未配置时，优先用官方开关关闭：

```sh
CODER_AI_GATEWAY_ENABLED=false
```

当前固定版本 AI Gateway 的启用项存在；关闭后其导航/入口不应出现。若现场镜像构建
不读取该配置，则最小影响是仍显示 AI 菜单但页面不可用——需要 W3 在最终 Coder 配置中
确认，不能靠 DOM 字符串替换宣称隐藏。

本目录只交输入；W4 未修改运行中的 Coder/4320，也未实际应用。
