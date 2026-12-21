# R53 第三轮合流验收

2026-12-21。中央 26e543c8 上组合 W1 3a80f07f、W2 360d2caa、W3 b7b15760、W4 20dabeea，隔离验证通过后按范围挑入 21 个提交，合流版本 6b3d9a78。逐文件比较与候选一致，git diff --check 通过。未带入未跟踪文件。两次日志分别在 target/r53joint-26e543c8 和 target/r53joint-merged03。

| 验收项 | 合流后从 git archive 复测 |
| --- | --- |
| 持久环境 | 模块 9 项、中央 entrypoints.py 3 项通过。Terraform 格式、错误 pip 解释器原地恢复、缺主机 URL 拒绝均通过。另用 terraform console 对原 locals 注入固定 UUID、临时 Home 和两个模拟完整镜像地址，真实 Python 3.13 ensure 后两个独立 current/bin/python 均可执行。 |
| 依赖安装 | envjoint.py 使用本地 HTTPS 源，安装 demo-pkg 和传递依赖，重开后可导入，移走 pip 后恢复。 |
| 包源 | 20 项通过。500 链接冷写一次、热写零次。只给基础摘要即可生成构建上下文，service.py 与原件一致，无部署清单。提供两个测试摘要可渲染部署清单。 |
| 目录 | 隔离 PG16 Unix 套接字，R38/R39/R53 等 13 个顶层测试通过，包括历史版本刷新、HTTP 读取与全超时 503。 |
| 门户 | 195 通过、17 跳过。生产构建通过。核对 GET /workspace-images，隔离后端响应代入门户组件，同一模拟 GPU 型号下 CPU、GPU 和同名模板第二项三个跳转通过。 |

仅完成源码及隔离联调，未推送或发布。模板仍为接入片段。下一步在隔离 CPU 试点接入正式构建的包源、证书和模板，登记经审核的当前镜像目录。验证终端、Jupyter、重启与换基座后再扩展到 T4。未在现网构建或部署镜像、修改工作区、目录或网络。
