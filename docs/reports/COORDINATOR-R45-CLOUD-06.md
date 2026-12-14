# R45 网盘第六轮复审与 NAS 联调

2026-12-14。W1 ae46886e 已合入 f7ed09c5。无新增 Worker 任务。

- 控制节点盘点确认 ra-app 有 /archive-ro 只读、/archive-store 可写、/var/www/html 持久卷，尚无两个公共库挂载。一个旧可写外部挂载及两个组文件夹继续沿用旧组。五个联合身份均未命中旧组。旧管理员和四个停用成员保持原样。四项归档定时服务均 active，最近一次成功。未授予任何新权限。
- 中央重跑 cloud-provision.py 2 项、test_provision 6 项。真实隔离 Nextcloud 首次创建中断时成员和非成员均 404，重试为 200/404，非交互删除本工具创建的挂载并回读成功。已有挂载变更后公共写入 403，回退选项与原值一致。
- scripts/review/r45/cloud-nfs.py 在真实 NFS4 同一文件系统的临时目录运行发布器。调用者 UID 1000，NAS 上临时目录 99:99、0700。两个合成库首次发布、同名冲突保留原字节、重复运行和清理通过。未写 datasets、models、历史论文或现有用户文件。尚不能据此断言容器及工作区可见或实际发布身份已就绪。

## 操作阶段

中央运行以下命令由操作者接入容器只读目录。省略 --apply 可只做预览。选择无上传的时间，ra-app 会短暂中断。不要运行示例 provision 配置。先确认 ra-app 的数据路径、镜像、OIDC、原挂载和 Compose 解析差异，仅为 app 增加两个子目录的只读绑定，保留原 Compose 备份。重建 app 后让 ra-web 重新解析后端，校验旧挂载、身份服务及网关。验证失败时尝试恢复原配置和服务，若回退本身失败保留备份并按输出排查。

```bash
cd /home/jay1an/coder/development
sudo /usr/bin/python3 -I scripts/operations/nextcloud-library-bind.py --apply
```

脚本已用本机 Docker Compose 和合成配置校验，scripts/review/r45/cloud-bind.py 四项通过，容器操作及回退使用模拟。现场执行待用户回传。此阶段不创建 Nextcloud 外部挂载或上传入口，不启动发布器。后续核对实际组及身份，先验收只读 DAV 和旧归档隔离，再联调发布与工作区同源。
