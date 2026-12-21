# R53 第一轮中央验收

中央 4a0a0ad9。W1 95c19784、W2 e41ef3ae、W3 520a4e34、W4 ab86a624 的增量都能应用。仅在 target/r53joint-4a0a0ad9 组合试验，未合流，未发布。没有重启工作区或修改线上数据。日志在该临时目录。

| 范围 | 结果 |
| --- | --- |
| W1 | 7 项通过。模拟 venv 测试不能证明默认激活。 |
| W2 | 独立 PG16 Unix 套接字，R38/R39/R53 等 12 项通过，命令行工具编译通过。 |
| W3 | 指定具备 pip/venv 的 R53_PYTHON，13 项通过，含本地 TLS 和离线缓存。 |
| W4 | 中央门户 187 通过，17 跳过。补齐生产配置后 npm run build 通过。没有纳入 W4 工作树未跟踪测试。 |
| W1 + W3 | 真实 Python 3.13、本地 HTTPS 索引、临时上游。加载 profile 后 pip install demo-pkg==1.0.0 成功，传递依赖 demo-dep 也能在新 shell 导入。启动片段本身没有设置 VIRTUAL_ENV、JUPYTER_PATH。移走 venv/bin/pip 后 ensure 仍 reused，命令落到基础 Python。 |
| W2 + W4 | 隔离后端经 HTTP 返回的三项数据替换前端 fixture，统一测试型号为 test-t4-16gb，CPU 两选项和 T4 默认跳转通过。两个模板含相同 environment 时选择第二项仍跳到第一项。 |
| W2 故障场景 | 不配置文件目录，所有模板读取超时，接口返回 200 空列表，无法区分故障与没有环境。现网只读核对已发布两条历史 GPU 版本，均不匹配当前模板，CPU 未登记。刷新程序遇旧版本直接报错，不能原样切换。 |
| W3 负载 | 500 链接合成页，首次写 urls.json 500 次共 28,456,990 字节。第二次没有请求上游，仍重写 500 次共 56,890,000 字节。按每个文件重写整个映射，缓存页也没有新版本刷新机制。 |

复现文件在 scripts/review/r53/joint。envjoint.py 和 index_probe.py 在候选根运行。joint_r53_test.go 放入隔离的 services/lab-policy/internal/httpapi，F 指向可写临时目录，使用独立 LAB_POLICY_TEST_DSN 执行 go test ./internal/httpapi -run R53Joint -count=1。second-template.tsx.inc 追加到隔离副本的 r53-workspace-create.test.tsx 后运行。严禁使用线上数据库跑测试。W4 首次联调中不同模拟型号导致无匹配，统一型号后通过，不计为缺陷。
