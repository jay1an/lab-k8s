# R45 公共库浏览上线与自动发布联调

2026-12-14。用户完成容器挂载和只读开放。中央复核五个 OIDC 身份，r22a、r22b、R44 验收学生及 r8-admin 对两个库均为 DAV 207 MG，r45-teacher 为 404。五个账号均没有同名的 Library Uploads。读取两台运行中工作区的 /proc/self/mountinfo，/datasets 和 /models 均为 ro NFS4，来源分别为 192.168.1.201:/nas/datasets 和 /nas/models。未写现场文件或改变工作区。

## 上传操作

```bash
cd /home/jay1an/coder/development
sudo /usr/bin/python3 -IB scripts/operations/nextcloud-library-auto.py --apply &&
/usr/bin/python3 -IB scripts/operations/nextcloud-library-verify.py --uploads ready
```

仅当前核实的三名学生和一名资料管理员加入本阶段。每次运行重新核对启用状态、身份与组，不自动把其他人的既有私人目录作为上传源。新成员后续另行开通。无须重启 Nextcloud。出现错误时提供终端脱敏输出，不反复安装。安装脚本不覆盖已有部署。

学生将文件上传到自己网盘的 Library Uploads/datasets 或 Library Uploads/models。已发布的文件在顶层 datasets 或 models 浏览，在工作区对应绝对路径读取。上传即公开给公共库使用者，论文和私人文件不得放入。重复相对路径不覆盖，换一个新名称再次提交。Library Uploads/results 下按库和相对文件名生成 JSON 回执。原文件仍在提交者个人空间，删掉原件不会撤回已发布内容。隐藏路径和 .part 后缀不发布。

## 运行边界

部署脚本安装 lab-library-r45.service 与 lab-library-r45.timer，上一轮完成约 30 秒后再次检查。控制进程通过 OCC 核验外部挂载、角色和存储，实际发布子进程使用 UID/GID 99，清空补充组。使用 W1 的发布器在同一 NFS 文件系统私有暂存，观察两次文件状态并核对复制前后，原子硬链接新增，成功或冲突后仅扫描专用路径。不变更原归档挂载、论文目录或工作区。若单个用户移动了上传目录，跳过该账号，恢复原名后再检查。

停止发布保留已有文件与只读入口，使用以下命令。

```bash
sudo /usr/bin/python3 -IB scripts/operations/nextcloud-library-auto.py --stop
```

## 验证边界

scripts/review/r45/cloud-auto.py 使用隔离 Nextcloud、临时本地卷和合成学生，复用实际 OCC、WebDAV 与发布逻辑。systemd-analyze verify 检查单元配置。现场计时器、UID 99 实际执行和新增文件跨网盘及工作区字节一致性尚待部署后核验，不能把只读挂载验证等同于已发布文件联调。毕业论文继续走独立流程。
