# R57 第七轮验收

在 16fc5902 临时导出中组合 W1 97ad4872..9d71adb3 和 W3 b66c26bb..c74a392a。运行端 8 项、接收端 20 项、joint05 的 10 项全部通过。后者使用一次性 PG16、W3 回环 HTTP、实际作业和 helper，Coder 和容器工具为替身。原六项 Linux 层测试分别运行 runtime、ingest 和 joint 均通过。W3 逐文件比对后合入 5248a1b7。W1 未合入，未开启账号或部署。

## 真实镜像

linux_layers.py --part joint --official 使用 8 GiB 展开、4 GiB 单层和 30 万成员的离线预算。W3 产出 1745817600 字节、manifest sha256:e4a037fe97b11d0f906be1b70d5784ad92ae4d590dbca21ad1f05f931ba36bf5。W1 _validate_layer_members 在判断目录之前调用 _safe_name，报 unsafe archive path。逐层读取 187315 个成员，只有第 0 层名为 . 的目录触发该判定。临时诊断只在成员遍历时过滤这条目录记录，保留原始归档和所有哈希计算，20 层 diff ID 全通过。诊断未写入产品或正式验收，不能作为放行证据。

中央新增 root-dir、dot-prefix、root-file、root-link。接收端全部通过，W1 原树和联合测试都误拒前两项，后两项正确拒绝。以 W1 树为当前目录运行中央脚本会加载该树的运行端和中央已合入的 W3。下一轮只需 W1。真实试点需显式配置展开预算并核实临时空间，不能沿用 4 GiB 默认值验证该样本。现网官方模板未改。
