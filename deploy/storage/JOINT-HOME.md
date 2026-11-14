# 联合验收：临时 NFS、个人 Home 与 Scratch（不执行）

## 前置盘点（只读）

- 读取现有注册表与 UID/project 范围：`/data/lab-storage-*/users`、`.control/registry.json`
  仅由管理员读取；记录已用 UID/project，不猜测、不复用另一套平台身份。
- 候选使用**新的测试身份/新根路径**（`/data/lab-storage-r6`），不改旧目录权限、
  不迁移旧 Home、不重绑 Coder UUID。

## 准备（管理员）

- 目录 `users/<uuid32>/home` 0700，project + inherit，硬配额（块与 inode）读回。
- Retain PV/PVC、只读公共卷（datasets/models，服务端 ro）、随工作区删除的 Scratch：
  **Scratch 仍关闭**（capabilities `scratchEnabled=false`）。
- NFS 导出只管理专属片段；`exportfs -v` 校验客户端列表与选项；目录准备/PVC Bound
  不等于挂载 Ready。

## 验收

1. Home 越限返回 `EDQUOT`；跨 UID 读写 `EACCES`；公共目录服务端 `EROFS`。
2. Stop/Delete/跨节点重建后 Home 文件与身份一致；Scratch 不启用。
3. 回滚：保留 Home/PVC/注册表；关闭新导出片段并 `exportfs -ra`；不删除旧数据。

NAS 未到货，不宣称性能/迁移通过。
