# 原 W1：只修实际安装包启动

沿用原分支/树，合入 `coordination-round13f-review-v1`。读 `docs/reports/COORDINATOR-R13F.md`；40 项模块通过，TCP/回环传输方向不返工。W4 已上线关闭，W3 并行补模板，无新 worker。

两个确定问题：

1. install.sh 创建 `/opt/lab-storage/current`，unit/helper/文档却都指 `/opt/lab-storage/releases/current`。统一一个布局，包括 probe、README、配置，不靠操作员额外手建软链。
2. 当前 copy 后只有 scripts-storage，compat 要 `LAB_STORAGE_REPO/scripts/storage`。从包外 cwd、清除继承 LAB_STORAGE_REPO/PYTHONPATH，包内入口 `--help` 直接 RuntimeError。参考 `deploy/platform/release/package-release.py` 的 scripts/storage + wrapper，做自包含安装产物，不依赖源码 checkout，不重打全套发布包。

让真实安装器支持只在自有临时目录生成待安装布局，或提取同一打包函数用于该模式；用它的实际输出验证入口、配置加载、unit/helper 路径能解析、runner 的合成 API 调用。不需要 root 来证明包内 Python 能导入。中央 `scripts/review/r13f-entry-probes.py` 的安装复制是本轮原布局复现；可适配新真实构建入口，但保留“包外 cwd/无继承变量/启动路径一致”的功能判据。

保留既有真实输入、三个 unit、只读 probe、任务/预算/registry、保数据回退。不重写 runner、不再只交 plan 输出或源码模块测试。root 硬配额/NFS/真实队列仍由用户与统筹联合执行；缺私密只保留引用，不读 live 私密，不 sudo/集群写/真实目录写。

交短报告 `docs/reports/W1-R13G.md` 与可直接运行的具体包入口，列实际包内验证结果；不整包 SHA/旧矩阵。
