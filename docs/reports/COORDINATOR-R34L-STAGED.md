# R34K 上线与 R34L 空盘门控窗口

2026-12-02，新加坡时间。用户完成单Policy导入，真实marker符合count1/control/acb5ce5f…。

## 已实际完成

- Policy库custom备份104522字节，pg_restore目录包含subjects/budgets/homes/storage_tasks；target/prepare-policy-r34k/private保密保存。
- 单Policy镜像发布acb5ce5f8fa87c02f264f88ccd7944f56d51864a220e4adb4b438559e22483ea，Ready；新增schema27/home_migrations真实存在。
- 三正常OIDC会话：r8-admin管理员、r22a/r22b成员，Home均READY；匿名/me401。24PVC UID/spec保留，未重启工作区，Runtime/Portal未更新。
- 正常受保护storage接口登记10000/10000/r8-admin；实际迁移CLI plan确认管理员权限、无活动预留/任务、100GiB，begin进入COPYING。
- CLI数据库凭据只进私有回环连接和子进程环境，未上命令行/日志/Git；临时port-forward已wait回收。

## 当前停点

`target/prepare-admin-empty-r34l`含旧PV/PVC完整快照、目标Volume/PV/canonical PVC、target、ARMED门控信息与只读源检查工具。
现有claim仍原UID/Bound，旧NFS PV Retain且server/share精确匹配本管理员目录；无Pod引用它。新卷未创建、claim未删、数据未改。
用户需控制节点sudo终端运行包内check_empty_source.py，只读检查固定源目录/data挂载并写本窗口receipt；匹配10000:10000/0700及data UUID，源非空则停。
源检查核心以普通用户临时目录验证空目录正例、非空/错误权限/符号链接拒绝；未伪造真实root检查receipt。
COPYING期间管理员暂不能启动新工作区，登录/管理及r22账号保持；不要用旧元数据越过本次检查。

## 后续受控切换

先核receipt nonce/创建时间与实际COPYING。canonical claim替换期间短暂停Runtime以防按旧NFS Home投影抢建claim；完整配置保留，失败finally恢复原replicas。
创建唯一新100GiB Longhorn Volume/PV，保留旧Retain PV和源；删仅管理员旧claim，等待Quota扣除后创建同名新PVC并核精确绑定，不做200GiB临时额度/过渡PVC。
正常switch→恢复Runtime→实际init/READY及磁盘/身份验证，再执行已批准旧成员/试验/备份/地址退役。通用非空复制不在本次范围。

本轮本地提交，不push；W1–W5无需新增任务。真实根目录检查、CSI切换、旧NAS退役尚未执行，不宣称迁盘完成。
