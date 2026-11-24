# 原W1：只封装已缓存镜像并备现场步骤

现在开始，原w1-platform-storage。读中央ROUND21J-UI-AND-PACK，13 OCI layout和init镜像已接受，不重新下载/build。

把现有13 layout转为可供ctr导入的归档，原缓存保留；带cpu-dev init归档准确全名/路径。交逐节点所需文件清单、可重复导入命令及最小check/prepare步骤：包/iscsi模块、已知/data UUID内专用目录、control临时NAS专用导出；只准备，不sudo/SSH/安装/导入。无额外SHA/frozen tree/新全平台安装器。

核对并修HOST-PREP关于shareManagerNodeSelector“无独立SC保证”的说法：1.13官方RWX文档明确是StorageClass参数。以所选版本官方源码为准，给lab-home-longhorn显式compute-only share-manager selector，并与全局系统组件selector协调，control不参与数据面/副本。离线渲染给出实际字段，不能只事后看Pod；不修改W3树，将更新写自己handoff供统筹统一class来源。

报告W1-R21J的成品路径和实际待执行步骤。仅真缺项才按原下载规则处理，不重下本批，不提前发布执行成功。
