# 原W2：补缺接口与实际证据契约

现在开始，原工作树`/home/jay1an/coder/worktrees/w2-round6-auth-evidence`；只改Policy、contracts/r21和报告。读中央ROUND21G-CLOSE-LOOPS、W5-R21F及统筹复核。

先小提交实现实际`POST /internal/v1/storage/home/backups/claim`：storage角色，worker/backend筛选、owner/Home卷实例关联、lease/attempt及到期重试；report校验同一租约，不让重复执行/过期结果写成功。空队列正常返回task:null，HTTP JSON与W3真实客户端一起对齐。把精确请求/响应写HANDOFF-R21G，不只写期望路由。

初始化由W3实际执行/观察，不要求Policy提前凭空initialized=true。定义并接收带owner/task/lease/PVC UID/UID/GID的初始化结果证据，成功再持久化；由W3完成受限初始化后报告，可合并Home task终态。禁止单纯加一个能随便置true的公共入口。身份注册同值重发幂等，改变已登记UID/GID/短名409，保稳定身份。

落实报告宣称但源码缺失的target_configured/target_state，来源为受控配置/观察，未配置明确阻断、不可永远写死不可用或默认成功；提供给Runtime的备份设置读取/desired接口，支持标准RecurringJob映射和结果回报。公共GET保持active/latest/items/backup_id，snapshot成功必须有真实source_snapshot_at/completed_at；失败不移动成功时间。

随机PG+真实HTTP验claim/report、初始化证据/错误租约、身份不可改、target状态与设置投影；与W3小ref联调一条实际请求，不把双方各自fake测试当通过。无真实库/集群/Secret/下载；报告W2-R21G。
