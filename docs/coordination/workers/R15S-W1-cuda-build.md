# 原W1：基础层已齐，继续实际构建

继续b744b67原分支/worktree。统筹当前只读截面：`target-r15q/cuda-devel-oci`的12个config/layer blob约5.16GB全部size完整、index已生成，下载PID不再运行；你的“2.2GB进行中”报告是旧截面。不要因新镜像源偏好重下这批层，也不再把基础镜像下载进度作为最终交付。

1. 用现有OCI实际本地读入buildah，完成cuda-dev构建，不覆盖旧cpu-dev；新产物新目录。先实际读入/解释器/工具小检查，不继续只交候选表。
2. **后续新依赖**优先缓存→中国大陆可访问可信镜像源→官方直连→最后Mac代理。目标必须版本/架构/ABI一致；PyPI镜像不代表它同步CUDA专用wheel，缺项才降级，不能改成非原目标torch。原总5,000,000 B/s、共享锁/单队列保持。已在途任务不切源重启。不要更改宿主全局代理或软件源。
3. 实际验证Python解释器与venv：不能假定从另一发行版复制/opt/jupyterlab即可得到可运行Python3.13；检查bin/python的真实目标、动态库/ABI及包目录，wheel cp313须与最终执行解释器一致。优先复用已有可用环境，缺项按上一条下载，不让用户另做宿主Python/root安装。
4. 完整离线wheel闭包、nvcc编译sm_75、torch实际导入与静态架构证据、只读根/非root/可写Home/tmp运行。复用之前入口/NSS/CA及可信workspace ID规则；不把无GPU的get_arch_list空列表当失败，也不宣称T4训练通过。
5. 交最终OCI/构建配方/工具结果及下一步节点导入输入，明确仍缺什么。不要在报告称后台运行前不核实进程；错误日志继续脱敏。

交 `docs/reports/W1-R15S.md`。无需等W2/其它worker，无root/节点SSH/kubectl/现场库/Secret/导入/用户Home操作，不新增worker或自动消息。
