# 原 W1 R33F：修好可重建 GPU 镜像和实际启动入口

沿用原 W1 会话/工作树/分支，起点 96b9101，不新 worker/代理/自动消息。读中央 `docs/reports/COORDINATOR-R33-REVIEW.md`。W2 已接受，W3 与你可同时修；W3 最后只等你的可用候选。

当前 13G OCI 有已知缺口，不导入、不覆盖原文件；修好后另名导出。只用本轮缓存，不重新下大镜像、不升级一批工具、不做瘦身项目。

## 必修

1. **把真实组装过程写入可重建配方。** 当前 Dockerfile 未包含报告所述 code-server/Jupyter/Node/lab-tools 复制，COPY 的 monitor/status 文件也未提供构建上下文；补 `build.sh`/明确输入清单/实际 Dockerfile，使用受控缓存多阶段或明确输入目录，失败不联网兜底。不能只有手工 buildah 操作记录。
2. **修的是模板实际 Jupyter 入口。** 当前模块调用 `/opt/jupyterlab/bin/python -m jupyterlab`，不是仅调用 `/usr/local/bin/jupyter`。正确处理 base Python/venv/shebang/依赖的实际组合，别只改一个 launcher。真实启动 loopback Jupyter，带测试 base_url，核对对应 `/api/status` 和 `/lab` HTTP 正常；退出后清理自己进程。防跨发行版拷贝导致的 ABI 缺失。
3. **验证当前模板固定接口。** `/usr/bin/tini`、`/bin/sh`、`/bin/bash`、`/usr/local/lib/libnss_wrapper.so`，及模板的 passwd/group/LD_PRELOAD→ensure-dev→Agent 启动前置所需命令。UID/GID31011和31012各自合成 Home，短用户名能正确解析、Home/dev可写；不借宿主已有环境补缺。
4. **实际非 root/只读根 smoke。** code-server 的 HTTP health、Jupyter HTTP、Python/curses、torch import/CUDA版本、监控 JSON/TTY 必需依赖；明确实际镜像解释器路径与运行方式，宿主结果不冒充镜像结果。No-GPU 主机明确 GPU 未验证，不算 CUDA 运算通过。
5. 交可执行 `gpu-smoke`，有卡时验证分配卡数/型号和小 CUDA 张量计算同步读回；无卡是明确 unavailable/非成功结果，不能以 CPU 计算或只 nvidia-smi 代替。

输出完整镜像引用/OCI manifest 标识、可用环境ID、路径/工具能力与安装文件清单给 W3，保当前 CPU 镜像和监控成品。标准必要版本标识即可，不全 SHA/旧矩阵。

无 root/真实账号/Secret/库/节点/集群/NAS/用户 Pod/导入/部署/Tailscale。下载原则仍缓存→可信大陆源/官方直连→代理最后、唯一队列总5MB/s，但本轮优先不新增下载。

提交源码与 `docs/reports/W1-R33F.md`，列真实重建/入口/HTTP测试结果和未验实卡项。本地提交，不 push。W5 等统筹合流后，不自动联系其它会话。
