# R29：管理员个人磁盘整理已验收，待控制节点导入

2026-11-29，Asia/Singapore。原 W2/W4 本轮关闭，无需新增 worker。

## 已验收

- W2 `43d1981` / `ccf19e5`、W4 `6a814c0` / `a39082f` 已合入中央；产品构建点 `81f6984`。
- 管理员详情按目标用户及当前卷读取已有用量缓存，保留真实采样时间；无记录仍为未知，不新采集、不填假零。
- 页面保留一份个人磁盘配置，退出独立 SSD 的旧查询和入口；未删除旧 API、表、目录或卷。
- READY 的旧任务编号仅作为折叠历史记录，PROVISIONING 才显示处理中；容量入口与限制不变。

## 独立检查

- 随机隔离 PostgreSQL 中的目标后端测试通过，未跳过：A/B 用量隔离、权限、过期观测、换卷及无记录。测试库及进程已清理。日志 `target/review-r29/admin-usage-test.log`。
- 合流前端 3 个目标文件、7 项测试全部通过，涵盖状态、容量及旧 SSD 查询退出。
- 正式前端构建及类型/契约/fixture 检查通过，production、fixture=false、dirty=false；构建来源与冻结点一致。
- 两镜像仅用缓存构建，无下载；OCI 为 linux/amd64，Policy USER 65532:65532，Portal USER 101:101。导入器默认检查通过，未导入。
- 仅 Policy/Portal 镜像补丁的服务端预演通过；新基线包含 20 份 PVC 与 2 个运行工作区 Pod。

## 待执行

更新包：`/home/jay1an/coder/development/target/prepare-storage-r29`，约 199 MiB。
Policy 镜像 cb77e42e…，Portal f8821ce7…；准确引用在包内 `images.json`。
新门户 JS `index-BhE2rdjZ.js`，CSS 沿用 `index-6niGPuUO.css`。

用户在控制节点终端执行：

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-storage-r29/tools/host_import.py \
  --bundle /home/jay1an/coder/development/target/prepare-storage-r29 --role control --execute
```

应输出 imported=true、count=2、services_updated=false。导入节点镜像缓存需要终端 sudo；本步骤不更新服务。

收到实际结果后，统筹运行 `storage_release_r29.py check`、`publish`，只滚动 Policy/Portal。
再以正常管理员/成员会话核对同卷用量、正式页面、原 PVC/Pod；不为测试启停工作区。

本轮无数据库迁移、磁盘扩容、NAS/Longhorn/模板/helper/Runtime/网关或网络变更。
现网仍为 Policy R25、Portal R27，不能将已验收和已构建说成已上线。
回退仅恢复 PLAN 中两个 Deployment 的原镜像，不操作用户数据。
