# Policy 查询 Coder 的只读凭据

2026-12-18 在 lab-control-01 的 jay1an 用户 crontab 增加每小时第 53 分检查。保留原有条目。运行副本和日志位于 ~/.local/state/lab-coder-read，目录权限 0700。任务不依赖 SSH 登录或 sudo。

脚本从 lab-policy-coder-read 取当前 ID，通过 postgres-0 只读查询该 ID 对应的实际 expires_at、所有者和权限，核对 workspace:read、template:read、user:read。剩余不超过 48 小时调用现有 rotate_coder_read.py，通过回环维护实例签发 7 天凭据并滚动更新 Policy。旧凭据按原定时间失效。进程锁防止重复运行。若更新 Secret 后部署中断，下次检查会恢复滚动更新。检查还覆盖 Policy rollout 和 Coder 工作区 API。没有启用外部通知。

## 巡检

在 01 以 jay1an 执行。第一条记录时间均为 UTC。正常检查时输出 skip，续期完成输出 renewed，错误记录 FAIL 并在下个整点后的第 53 分再次检查。

```bash
cat ~/.local/state/lab-coder-read/last
journalctl -t lab-coder-read -n 10
/usr/bin/python3 -IB ~/.local/state/lab-coder-read/check.py
```

第三条仅检查。待续时加 --apply 可执行到期检查及续期。若连续失败，检查 01 的 kubeconfig、维护账号输入、固定版本 Coder 二进制、数据库及原维护脚本。脚本校验原维护脚本摘要，升级 Coder 或改动原脚本后需复核版本、权限和摘要，再同步运行副本。敏感维护日志只在私有目录查看。

源码位于 scripts/operations/coder_read_renew.py。用 python3 -IB scripts/operations/test_coder_read_renew.py 模拟 48 小时边界、未到期、到期、已过期及只检查分支。未修改生产时间或强制提前签发。停用时用 crontab -e 仅删除含 /lab-coder-read/check.py 的条目，保留其他任务。安装前快照在私有目录 cron.before。

2026-12-18 09:53:02 UTC 首次 cron 实际执行，skip、scopes=verified、rollout=ready、workspaces=200。cron 服务开机自启，任务表与预期逐字节一致。

2026-12-23 09:53 UTC 首次自动续期已完成，上一份凭据原定于 12 月 25 日 17:42 北京时间到期。12 月 23 日 16:53 UTC 再次巡检，返回 `skip`、`scopes=verified`、`rollout=ready`、`workspaces=200`。新凭据有效至 12 月 30 日 09:53 UTC。后续以最近巡检的实际有效期为准。这个任务只维护 Policy 的 Coder 只读访问，网关证书另行续期。
