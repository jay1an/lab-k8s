# R45 容器挂载完成与网盘只读开放

2026-12-14。用户执行 nextcloud-library-bind.py --apply 成功。ra-app 以 UID 99 验证 /datasets、/models 只读，原归档挂载保留。重建前后 IdP 出口 172.30.10.4，发现端点 200，控制节点两个本地来源的门户、登录重定向通过。Compose 备份为 /opt/research-archive/docker-compose.yml.before-library-tmpu2ezt275。无需重复重建。

中央执行 nextcloud-library-verify.py --before，r22a、r22b、r45-teacher、r8-admin 的 OIDC subject 与组核对通过，DAV 根目录均 207，两个目标名均 404。NAS 两个目录目前为空。尚未开放线上网盘目录。

## 控制节点下一步

```bash
cd /home/jay1an/coder/development
sudo /usr/bin/python3 -IB scripts/operations/nextcloud-library-read.py --apply && /usr/bin/python3 -IB scripts/operations/nextcloud-library-verify.py
```

第一步复用 W1 限定空组与只读回读流程，仅允许已核实的学生组和 lab-library-admins 资料管理员组。第二步以项目用户独立执行登录回读，不向 root 传递账号凭据。预期两名学生和管理员均为 207，教师测试账号为 404。无需切换服务。验证失败后保留输出，独立验证本身不会更改授权。如需撤回此次创建的挂载，使用 sudo /usr/bin/python3 -IB scripts/operations/nextcloud-library-read.py --rollback，核对记录的 ID 与目录后撤回，保留 NAS 文件。

中央复跑 scripts/review/r45/cloud-read.py，隔离 Nextcloud 实例中首次创建、重复运行、学生与管理员两库 207 MG、非成员两库 404、写入 403、撤回均通过。8 项登录回归通过。未对现网写入测试文件。尚未启动自动发布、创建个人上传入口或切换历史归档。没有新的 Worker 任务。
