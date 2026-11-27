# R26H：定向验收通过，控制服务与开发镜像包已准备

2026-11-28，新加坡时间。读取原W3 eb961bd报告/aa6305a产品，中央合入至157b9de。
本轮不新增worker，不重复已通过的W5镜像运行、W4截图或历史全矩阵。

## 验收与合流

中央独立复测：startup_lock、parallel_dev、unreadable_dev、ensure_dev_test、入口逐字一致性
及HomeInit Go目标全部通过。目录例程子shell退出后，实际flock已释放且Agent阶段可继续。
无flock的特殊fallback不在实际内核锁测试范围；部署模板前核实目标镜像提供flock，不声称
所有fallback故障均已覆盖。不可读目录明确失败、原inode及数据保留。

W1/W3/W4本轮产品已合，原W5镜像结论沿用。Runtime二进制和Portal正式生产包已构建；
Portal production/fixture=false/dirty=false/source_verified=true，来源157b9de。
模板原中央目录缺本机provider缓存，已在独立包副本中使用既有runtime-pack完成离线
init/fmt/validate；没有下载、修改worker或改中央锁文件。

## 已准备产物

`/home/jay1an/coder/development/target/prepare-development-r26`（0700）：

- Runtime OCI 173.3MiB，manifest `255c5247a39614e8c8801e91addef9e0e5073fafb139d66ac1779fd9777b309c`。
- Portal OCI 21.5MiB，manifest `c6ab93b97218304f2b932aa5cb4f460954eb862b89e87e69d55d6c25a1eae653`。
- 使用既有rootless构建缓存、pull=never/network=none，无新增下载或宿主daemon。
- `compute-r26/`为两计算节点用的独立复制包：原W1诊断镜像1.7GB，固定manifest9dac2333…，
  两UID只读根/drop ALL/工具/loopback及私有containerd固定引用证据沿用，不再重建。
- 模板tar与缓存校验、实际两owner的网络清单已准备，均未上传/激活/apply。

只读现场刷新确认3节点Ready，两现有workspace Pod仍原UID/原镜像/Running。
控制服务两个目标与网络两个Calico对象实际server dry-run通过；未写持久对象。
PLAN记录20份PVC的UID/spec与2份运行工作区UID，发布前再次核对，变更即停止。
网络输入使用Coder user UUID而非worker示例的workspace UUID，STUN默认关闭。

## 下一步准确命令

用户在控制节点终端执行：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-development-r26/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-development-r26 --role control --execute
```

应 `imported=true/count=2/services_updated=false`。这里只导入Runtime/Portal；需sudo写节点缓存，
统筹不绕过交互。收到结果后执行development_release_r26.py check/publish，仅滚动这两服务。
Policy/Coder/数据库/网关/个人磁盘和用户Pod不在本次服务更新范围。

之后再交计算节点导入与新模板目录/工具/网络联合验证；不自动升级正在运行的工作区，
升级需要用户选择停止时机。模板沿用当时现网变量并扩充catalog，不用关闭应用的诊断profile
覆盖现网配置；旧环境ID/镜像继续保留。

本报告时未root导入、未更新服务或模板、未apply网络/路由/VPN，现网仍R25。
个人文件、PVC、预算、旧路由、.kube与全部未跟踪W5报告保留。
