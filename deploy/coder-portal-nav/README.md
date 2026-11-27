# Coder 导航最小前端补丁（固定 v2.38.7）

`CODER_SUPPORT_LINKS` 在 `FeatureAppearance` 未启用时不会生效：默认 appearance fetcher
忽略该配置。因此不再依赖环境变量，改用固定版本源码的最小补丁：

- `coder-nav.patch`：三处
  1. Navbar 增加中文“返回实验室门户”，固定同源 `/lab/`；
  2. 隐藏 Agents 导航（保留 `canCreateChat` 判断的补丁位，不修改后端 RBAC/authcheck）；
  3. 直接访问 `/agents` 重定向 `/workspaces`。
- 手机菜单同样把 Agents 项替换为“返回实验室门户”。
- 未修改终端/Jupyter/VS Code/SSH 所需的工作区 Agent，也未改许可证/授权判定。

## 构建（固定原版源码）

```sh
cp -a coder/site /tmp/coder-site-patch
cd /tmp/coder-site-patch
patch -p1 < /path/to/coder-nav.patch
npx pnpm@10.33.2 install --frozen-lockfile
npx pnpm@10.33.2 build          # 产物 out/assets/*
```

本机已在固定源码上实际构建成功；Storybook `NavbarView/For Admin` 截图确认
“返回实验室门户”存在且 Agents 消失，工作区 Agent 代码未改。

## 候选接入选择

统筹使用现有 Caddy 的 GET/HEAD 静态资源路由，保留全部原 API、登录及 WebSocket 代理通路。`overlay-proxy.mjs` 不作为候选生产入口，其完整代理通路未通过生产验收。实际接入与回滚见中央 `docs/coordination/executed/R12W4/README.md`。

## 资产覆盖

官方二进制嵌入静态资产，没有 `--site-path` 覆盖入口。不要重建整个 Go 项目，也不要
在网关替换 HTML/字符串。构建后的入口**哈希名会变化**，需要把旧入口映射到新文件：

| 旧入口（当前 Coder HTML 引用） | 新入口（本次构建） |
| --- | --- |
| `/assets/index-qvI9HJFv.js` | `index-Cs7s5Jlh.js` |
| `/assets/index-9dyBvm7O.css` | `index-DTBeDh2s.css` |

用只读静态 overlay 服务（`overlay-proxy.mjs`）或 W3 网关等价规则：

```sh
CODER_UPSTREAM=https://coder.internal:443 \
OVERLAY_DIR=/srv/coder-portal-nav/out/assets \
PORT=8088 node overlay-proxy.mjs
```

规则：只处理 `GET/HEAD /assets/*`；旧入口按 `overlay-map.json` 映射到新文件，新入口
自身引用的新 chunk 直接从 overlay 读取；其余路径（HTML、登录、API、WS）原样反向代理。
未命中 overlay 的资源回退官方 Coder。HTML 不修改、不做 DOM/字符串注入。

旧哈希来自当前固定 v2.38.7 实例；升级 Coder 或重建前端后必须重新记录旧/新入口并更新
map，不能长期硬编码。新 chunk 文件名 hash 变化不影响，因为新入口引用新的 chunk。

## 验证

- 固定源码 Storybook 构建成功，`NavbarView/For Admin` 实际显示“返回实验室门户”，
  文本中无 `Agents`；截图在忽略 target。
- 运行中的 Coder 未部署 overlay；W3 接入网关/静态服务后再做真实 `/workspaces` 验收。
- 工作区连接 Agent、终端/Jupyter/VS Code/SSH 未触碰。

## R24 常用页中文适配（固定 v2.38.7）

`coder-zh.patch` 是叠加在 `coder-nav.patch` 之上的**限定 UI 节点**补丁，覆盖：

- 创建工作区页：General → 常规、Parameters → 参数、Create workspace → 创建工作区；
- 工作区列表：Workspaces → 工作区；
- 工作区行：启动/停止工作区、停止确认按钮；
- 工作区操作：停止/启动说明与 Stopping。

不翻译用户输入、工作区名、代码、终端、日志、GPU 型号、Token、API/回调/WebSocket 语义；
不维护完整上游 Fork、不重编 Go 后端、不升级固定版本。模板参数中文由 W3 提供，本补丁只覆盖
上游外框。未覆盖的英文（如部分空状态、设置页/审计页文案）明确保留为残余英文。

构建顺序（固定源码副本）：

```sh
patch -p1 < coder-nav.patch
patch -p1 < coder-zh.patch
npx pnpm@10.33.2 build
```

本次已在固定源码副本上按上述顺序实际构建 exit 0，产物在忽略目录
`target/coder-portal-nav-assets-r24/`；未部署、未替换运行中 Coder。真实 Coder 当前入口
哈希与构建哈希不同时，按 overlay-map 更新 old→new，不能复用旧哈希。

视觉/设计归属：R24 的 Coder 风格方向参考 unslop（作者 Damir Sokolovsky，CC BY 4.0）；
产品页面不展示该工具流程说明。

## R24G 干净交付目录

- `/home/jay1an/coder/worktrees/w4-round6-joint/target/coder-portal-nav-r24g/`
  - `index.html` 引用本次真实入口 `/assets/index-BFe2MSiB.js`、`/assets/index-DTBeDh2s.css`；
  - `assets/` 为该入口引用的全部 chunks/CSS；
  - `overlay-map.json`：旧固定入口 `index-qvI9HJFv.js`（以及旧导航构建
    `index-Cs7s5Jlh.js`）→ `index-BFe2MSiB.js`；旧 CSS → `index-DTBeDh2s.css`；
  - `BUILD.md`：固定 v2.38.7、nav→zh 补丁次序与构建命令。
- `coder-zh.patch` 另覆盖 `DynamicParameter.tsx`：创建后固定/临时参数/预设/可从链接预填；
  以及详情页 Update and restart/Update and start/Start/Restart/Cancel 等主按钮。
- 所有 index 引用已用脚本核对存在；未混入多轮旧 index/CreateWorkspace/DynamicParameter 旧 chunk。
