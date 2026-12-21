# R53 第二轮中央验收

中央 e0783598，按每位 worker 的两轮提交增量组合到 target/r53joint-e0783598，未带入未跟踪文件。四份 diff 检查通过。隔离联调完成，暂缓整批合流。未修改线上服务、账号或工作区。

| 范围 | 实测结果 |
| --- | --- |
| W1 b41bd32a + W3 fae70ccd | 7 + 19 项通过。envjoint.py 使用真实 Python 3.13 venv 和本地 TLS 源，启动激活、安装含传递依赖的包、重开、移走 pip 后恢复通过。index_probe.py 的 500 链接首次写映射 1 次 123280 字节，命中写 0 次。 |
| W2 360d2caa | 隔离 PG16，13 个顶层测试通过，含 R38、R39、旧记录刷新、生成器 HTTP 读回、全超时 503。未连接生产目录。 |
| W4 20dabeea | 中央门户 195 通过、17 跳过，生产构建和包检查通过。将 W2 隔离 HTTP 响应 catalog.json 代入门户并统一测试型号，CPU 和 GPU 默认链接均通过，追加 second-template.tsx.inc 后同名环境第二个模板正确。此处为组件联调，浏览器证据来自 W4。 |

## 新增复现

1. W1 的 integration/template-env.tf 第 10、12 行等不符合 HCL 语法。即便改掉语法，var.workspace_image 仍是完整引用，按当前模板 main.tf 第 632、951 行，真正运行的是 local.workspace_image。把完整引用传给工具实测报 LAB_ENV_IMAGE_DIGEST 格式错误。直接删除 sha256 前缀也会保留仓库路径。第一轮联合测试直接注入正确摘要，因此没有覆盖模板。
2. 临时 venv 的 bin/pip 改为调用基础解释器，ensure 仍成功，pip --version 指向基础目录，python -m pip --version 指向个人目录。缺少主机的 https:///simple/ 也被导出。组合目录运行 python3 -IB ../../scripts/review/r53/joint/entrypoints.py -v，三项均复现，见 entry.log。只使用临时 Home。
3. W3 的 render_deploy.py 只有同时提供基础和应用两个摘要才生成 Dockerfile。仅给合法基础摘要和输出目录，退出 2，缺少 --app-image-digest。首次构建还没有应用摘要。需拆开构建输入和最终部署渲染，保留正式清单校验。

W1、W3 并行修复。W2、W4 无需改动。后续从新组合复测，合流后核对契约及重新验收。真实模板、目录登记、包源镜像和集群网络尚未发布。
