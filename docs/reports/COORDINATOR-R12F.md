# R12F 验收与页面更新

2026-11-17，新加坡时间。W1 `f64556d`、W4 `b156f6b`/`9ffa3fb` 已合入中央 `914e055`。**新版门户已上线并通过真实浏览器；真实逐卡采集和两个 Coder 导航要求仍待完成。** 不新增 worker，不重做整包 SHA/发布封装。

## 现场续验：镜像已导入，首次四卡通过，连续更新失败并暂停

用户完成两节点导入，实际缓存核对成功；五对象试部署、两Pod零重启，四张Tesla T4/每卡15360MiB及真实页面4项通过。运行时每节点约0.003核/3MiB，无GPU资源申请。

**连续更新未通过**：真实API对带resourceVersion的POST返回500（`resourceVersion should not be set on objects to be created`），两样本时间/版本均未前进。此前模拟第二次发布只覆盖了409/PUT，没有模拟该创建前校验；dry-run也未触发它。已按[实际记录](../coordination/executed/R12F/README.md)只暂停新DaemonSet，desired/Pod均0，数据保留。原W1的R12G任务已加入这一首要修复和测试；W4原导航任务继续，不新worker。下文“尚未部署/导入”是本轮较早状态，按本段更新。

## 通过且已生效

- 生产缺可信 issuer 的构建明确失败；W2 正确输入的正式构建成功。类型检查及资源/额度相关 10 项通过；Resources/collector Go 测试通过。
- 新门户去 CPU/RAM 总和，GPU 型号分组不重复全局分配数，NAS 按集群外存储处理；节点用量条、unknown 与过期分别显示。控制节点的 GPU 主体已隐藏。
- 统筹已更新候选 Portal 的静态文件和五字段身份 JSON。为缩短开发迭代，用只读 projected ConfigMap 提供静态文件，沿用原 Nginx 镜像；**不是重新构建了 Portal 镜像**。实际部署覆盖层见 [执行记录](../coordination/executed/R12F/README.md)。
- 更新后实际候选 HTTPS **真实浏览器 10/10**：成员/管理员真实 OIDC 同 UUID/角色、刷新、三节点、控制节点无 GPU 主体/误报过期且有用量条、完整 Coder+IdP 退出、另一身份隔离、再登录要求密码。无请求拦截替换、无 TLS 绕过。结果 `target/review-r12f/live-browser.json`，截图 `resources-live-released.png`。
- 更新后五个应用与 A0 PostgreSQL 均 1/1 Ready；未改用户数据、Home、额度或工作区。

## W1：程序通过，实卡仍未接入

- 镜像已构建导出：`target/review-r12f/lab-gpu-collector-r12f.oci.tar`，固定引用 `localhost/lab-gpu-collector@sha256:2a83ef4d36a86b194ffd8b98b3b14ce20ecad6c99d1ef87b8074532b2bb08f3a`。
- 该镜像已在私有 user/net namespace 中以 UID/GID 65532、只读根、无 capabilities 运行；**假 SMI + 假 API** 连续两次发布（POST，随后冲突并 PUT），得到两卡合法样本。不是四卡实测。结果 `target/joint-build-r10-v1/qa-r12f-collector/chain-result.json`，日志 `collector-image-smoke-2.log`。另有真实消费者样本与第二次更新针对性测试通过。
- 仍发现源清单的显式 env 和 reader Role/RoleBinding 仍指向旧 `lab-coder-telemetry`，覆盖了已修正的程序默认值；且缺 NVIDIA utility 注入环境。不能接受报告中“已统一”的全部结论。原 W1 只修这几个配置，见 [小任务](../coordination/workers/R12G-W1-final-wiring.md)。
- 统筹已准备正确的站点覆盖层：写入 `lab-resources`、RuntimeClass nvidia、`NVIDIA_VISIBLE_DEVICES=all`/`NVIDIA_DRIVER_CAPABILITIES=utility`，保留非 root/只读根/无 hostPath/不申请 GPU。**尚未 apply，计算节点尚未导入镜像。**
- 已请求用户在终端复制并导入两台计算节点镜像；统筹没有这些节点的 SSH 登录凭据，sudo 也需交互。导入工具只允许 `lab-t4-01/02`，在控制节点拒绝执行。完成后由统筹部署并核对四卡型号/显存/利用率与第二次真实更新，不提前宣称硬件已接入。

## W4：三个小项仍需交实物

- 无 GPU 控制节点仍有“展开逐卡详情”按钮，需一起隐藏。
- 统筹已在实际 Coder 进程设置 `CODER_SUPPORT_LINKS` 并重启，**真实页面没有返回门户链接**。上游未启用 FeatureAppearance 时返回默认 appearance，忽略自定义链接；配置被接受不等于导航生效。记录 `target/review-r12f/coder-navigation.json`。
- AI 聊天入口仍未隐藏。当前不采购 Premium、不改许可判定；选择固定 v2.38.7 的小前端补丁，同时做返回门户和隐藏聊天，保留工作区连接 Agent。原 W4 交实际可加载产物与局部浏览器证明，见 [小任务](../coordination/workers/R12G-W4-coder-navigation.md)。不重建整个 Coder Go 项目，不把 UI 隐藏当后端授权撤销。

W2 关闭，W3 暂停。未部署采集 DaemonSet、未启用 Home/准入/模板/工作区/GPU 任务，未改网关或恢复旧演示；全部数据保留。
