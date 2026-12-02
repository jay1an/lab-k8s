# 原 W3 R33G：只收尾最终输入校验与复现入口

沿用原 W3 会话、工作树/分支，起点29b6765。读中央 `docs/reports/COORDINATOR-R33F-REVIEW.md`。Jupyter/public claims 的两个实际求值目标已通过，三个 TestR33 消费者目标已通过，**不重做这些功能**。W1 仍未完成同一镜像 torch+Jupyter，等它的 R33G 成品再同步镜像标识；你可以现在先做本项。

## 两个实际失败入口

中央 `scripts/review/r33f-final-input-review.py --source <本树>`：

1. renderer 输出 `/任意自有目录/final.tfvars` 后，checker 按该文件父目录找 main.tf，导致 FileNotFoundError。源模块位置须相对工具或显式参数解析，不能由输出目录猜；任意合法输出目录都应能校验。
2. renderer 接受另一个有效 owner，但 checker 硬编码 r22a 字符串，报 missing public claims。按调用输入/最终配置核对 owner 与仅 models/datasets 的精确映射，保非法 owner/额外用户或任意 claim 拒绝；不要仅放松为非空。

使用实际 Terraform/HCL 求值或稳健的已知输入解析，避免固定空格字符串导致 fmt 后误判。默认 profile 路径、占位镜像拒绝保持。新测试必须是真正 render→check，不能只查生成字符串或另手写一份 profile。

## 剩余交接

- 将你 R33F 生成 actual W2 Decide JSON 时**已经使用的**回环PG/producer或Go overlay源与准确命令一起交付，冻结后能复现；不只存一份 JSON。捕获响应兼容性与完整在线/实卡验证分开报告；消费者不要重写可信 UID/GID 适配夹具，应让测试对象匹配原可信数据。无需重写服务/新增协议或旧全矩阵。
- W1 真正可用后再同步最终环境ID/镜像引用/入口，执行最后的 render→check/capability短测。不采用旧13G或缺torch的r33f，不以等待W1阻塞前两项。

报告 `docs/reports/W3-R33G.md`，列实际结果、W1消费ref或仍待项。无 root/真实账号/Secret/库/集群/NAS/Pod/额度/发布/下载/Tailscale，CPU active9d/原工作区/个人盘保持。不改W1/W2，未完成真实镜像时不声称可上线。本地提交不push，不新worker/代理/自动消息；W5在统筹合流冻结后短验。
