# R33F：配置/消费者主要修订通过，镜像仍未完成

2026-12-02，新加坡时间。本轮读原 W1/W3 实际提交并做定向复核，没有集群/镜像导入/用户工作区操作。

## W1 b28fb92：不能接受为完成

报告明确标记未完成：旧 r33 有 torch 但 Jupyter 坏；新 r33f 的 Jupyter 版本可运行、tini/nss_wrapper 存在，但 `torch` 是 ModuleNotFoundError。**当前没有一个最终镜像同时通过两项。** 新 OCI 未导出，HTTP/身份/只读根/有卡 smoke 尚未完成，不能让用户导入旧包。

新增 build.sh 尚未形成可靠交付：

- 继续从两个镜像替换整棵 Python/venv，最终解释器/包安装环境未对齐；
- 脚本引用同目录 workspace-status.py/workspace-monitor.py，但两文件都不存在；
- 没有交 smoke/gpu-smoke；
- buildah from 未显式禁止缺缓存时拉取，且没有固定实际缓存 store；后半失败时本次容器未统一回收。

不执行已知缺输入/已知不兼容的重建，不为验收再解包大镜像或做全 SHA。原 W1 续做同一交付，优先使用已正常工作的 CPU/Jupyter Python 环境，从已有 wheelhouse 离线安装 torch/CUDA 依赖，避免继续交替换坏两个解释器。具体实现由 W1 按真实缓存决定，成功标准是同一个最终镜像的实际入口同时通过。

## W3 29b6765：原两配置目标关闭

原产品 eabfd8d/6a405a3 与 report 已读取，尚未整体合入。

- 中央 `r33-profile-review.py` 实际 Terraform 求值：Jupyter true，试点 claims 为 models/datasets，**2/2 通过**。
- 原完整 Handler、HTTPProvider/StrictProvider、捕获 W2 响应三个 TestR33 系列定向运行通过（含错 count/model 子例）。
- 原 profile/render 测试通过。捕获响应证明数据形状兼容，不把它说成现场 T4 或完整在线调用已验证。

## W3 最终生成文件校验仍有两个可复现缺口

新增 `scripts/review/r33f-final-input-review.py`，仅合成 owner/镜像与自有临时目录，**0 passed / 2 failed**：

1. 按工具说明 render 到任意输出目录，再对生成文件运行 check，render 0、check 1；校验器错误地按输出文件的父目录找 main.tf，报 `/tmp/main.tf` 不存在。
2. 给另一个显式有效 owner 渲染，配置正确包含该 owner，但校验器仍硬编码旧 r22a 字符串，check 2 / missing public claims。

证据 `target/review-r33f-final-input/review.json`。修源模块路径和输入 owner 的校验方式，不能放松为任何非空文本即通过；生成后的真实配置才是交付对象。无需重做已过的 Jupyter/public capability 或整个 Runtime。请把本轮实际 W2 响应生成时已有的 producer/overlay 源和命令随 QA 保存，便于冻结后独立复现，不仅留一份捕获 JSON。

## 下一步

原 W1/W3 R33G 提示词可同时发；W1 交一个真正同时通过的镜像，W3 只收尾最终校验/复现入口，最后同步 W1 的可用镜像标识。W2 已接受，无新任务；W4 暂停，W5 等完整候选合流冻结后再短验。

所有本轮真实 GPU/额度/Grant/模板发布/节点导入仍未执行；当前 CPU active9d、用户实例、盘和原权限保持。没有 root/NAS/真实库/公网/Tailscale 操作，不重跑旧矩阵/全 SHA，小轮本地提交。
