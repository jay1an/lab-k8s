# 原W1：本地修镜像封装，补初始化镜像

现在开始，原w1-platform-storage，只改longhorn-pilot、自有缓存及报告。读中央ROUND21H-PILOT-READINESS及统筹复核。

13镜像config/layers文件已齐，约1.416GB，无.part，**不要重下**。当前index.json的digest指向blobs里不存在的manifest，字节在根manifest.json；annotation只写longhorn-engine:tag等短名。修为正常可读取的OCI layout/归档，保原registry manifest字节/内容地址，使用与chart一致的完整仓库镜像名。补单manifest入口正常处理，不增加整树SHA发布流程。

修下载器后续默认代理硬编码：新下载缓存→可信大陆镜像→官方直连→必要时10.0.0.180:7890，保总5MB/s/现有中央锁单队列。本批不因换源再取层。

提供LAB_HOME_INIT_IMAGE：优先复用具备/bin/sh、stat和非root写探针能力的本地CPU/小镜像；中央报告有当前运行镜像，确认实际工具及可导入路径，不为init另下大型CUDA。交准确全名、两compute未来导入清单。

交最小主机前置和部署材料：iSCSI/NFS依赖、两compute /data挂载UUID、数据面compute-only（包括shareManagerNodeSelector等真实参数）、control临时NAS专用备份目录/导出及启动检查。无格式化/整盘quota/新安装框架。标准工具只读打开成品验内容可达，不sudo/安装/导入/现场写。报告W1-R21H，实际缺项精确列出。
