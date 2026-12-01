# R31 联合验收未通过：只修四方接线与观测边界

2026-12-01。四份报告都已读，W1 e3a4bf0、W2 c24376a/2ff29ce/a02877c、
W3 6ffa344/7048b30、W4 bf7a414/b0e0d46。本轮没有合入任何R31产品、构建部署包、
下载镜像、sudo、迁移或更改现网。线上仍R30K；只读快照B工作区Pod UID 1d29de88…Running。
W4三份旧未跟踪测试原样保留，没有移动/删除/提交。

## 通过部分

- W1原8个单项测试通过；不需要重做整套CLI/旧存储观测。
- W2原TestR31在中央自有随机PG执行通过，无skip；原平坦metadata正对照及显式旧build拒绝通过。
- W3原PublicVolumeClaims测试和NAS八对象render测试通过；启动单样本时间线及未擅自调参的
  结论接受，30s空档成因仍未被日志证明，不为交付数字而硬改或重启测速。
- W4原3个R31展示用例通过。未用全部143项/历史矩阵代替本轮实际接线验收。

## 阻断与可复现结果

### W1生产者→W2实际HTTP

中央运行真正的workspace-status.py（临时cgroup/Home，合成owner/workspace）并包装官方metadata，
送入W2真实handler/随机PG。返回全unavailable：
W1输出identity嵌套、cpu.cores/usage嵌套、memory.current_bytes、gpus对象；W2已公布契约要求
顶层owner/workspace、平坦CPU、memory.used_bytes、gpus数组。W1还缺disk.used_bytes/volume，
GPU显存为MiB字符串而非byte数值。不能仅让双方各自fixture通过。

另W1中央3目标均失败：实际sleep延迟约0.2s、CPU差分0.02秒应约0.099vCPU，却按请求interval
0.01秒报2.0vCPU；malformed cpu.max被报unlimited；disk缺used_bytes。GPU timeout15s也超过
W3 metadata10s，源故障会拖掉整条观测。交W1修固定格式、实测经过时间与独立故障。

### W2解析/时限/公共批准

中央7组合子例：2通过（平坦正例、旧build拒绝）/5失败：
首条build上游无5s deadline；实际W1源不兼容；缺build/Agent仍fresh；source unavailable残留
数字被升fresh；CPU limit=0仍fresh。原TestR31另通过，所用PG库和进程统一清理。
GPUs数组没有独立集合状态，目前无法表达“已确认0卡”与“整个GPU源采集失败”；补最小
`gpus_status`，保数组类型。不给观测新增授权能力。

W2报告称公共NAS名单已固定，但产品并未接W3的新public_volume_claims。
store/runtime.go仍全owner写死volume_claims=[Home,datasets,models]；必须改为服务端受控
owner批准映射（默认空）并在实际Decide输出新字段，不能只有文档或模板开关。

### W3真实Home/旧decision下准入

原测试不带真实HomeClaim，漏掉下面3项（中央全失败）：
- HomeClaim存在且只在PublicVolumeClaims批准models时，homeViolations仍将它判成别人卷；
- 只有旧W2的普通VolumeClaims名单时，可写公共mount被放过；
- 容器mount只读但Pod PVC引用readOnly=false仍被放过。
需要统一各约束对批准公共卷的认识，缺批准保持拒绝，引用和各容器使用点都只读，不删除Home隔离。

NAS四个PV均没有claimRef精确预绑定；补到各自owner namespace/claim，再交默认只读预检。
模板还需同步W1修订后脚本、固定WORKSPACE_HOME_VOLUME；不要用PATH常量覆盖镜像已有工具路径。
未apply公共卷，不开放workspace直连NAS管理/NFS或备份目录。

### W2实际响应→W4显示

中央把W2 handler实际200响应原样交组件，触发 TypeError: reading 'length'：W2 gpus是数组，
W4读gpus.items.length。memory.usage_includes_cache也被前端读成includes_cache。

原3测试通过、中央新增4项失败：实际响应崩溃；98.4Gi正常文件系统开销也被精确!==判断成
“更可能扩容前”；读取失败后旧runtime仍显示实时；focus+visibility同轮造成双reload。
代码另见每次请求无序号、隐藏只停timer不使旧Promise失效；补延迟Promise验证，不能声称已测。
GPU卡目前仅显存总量，补已用/总量和相应状态。

## 最小下一轮

先读 [统一目标契约](../coordination/R31F-SHARED-CONTRACT.md)，已把平坦producer、公开gpus数组+
集合状态、内存字段映射、server公共批准固定，避免再让四方猜格式。

四份R31F提示词可同时发给原W1–W4。W2先交小契约与配置说明；W1产出固定JSON；W3可先修
NAS/准入，最终复制脚本等W1；W4可先修状态与显示，最终整链等W2。W5暂不开始，不新开worker。
已过的启动分析/原单项不返工；本轮没有可供用户sudo的发布包。

## 复现

在中央 /home/jay1an/coder/development：

```bash
python3 scripts/review/r31-producer-boundaries.py --source /home/jay1an/coder/worktrees/w1-platform-storage
python3 scripts/review/r31-review.py
```

支持--part producer/policy/runtime/portal/nas及--w1/--w2/--w3/--w4指定树。实际生产者→HTTP→
渲染使用自有临时文件/数据库和合成身份；无真实账号/Secret/业务数据/个人文件写。
证据在target/review-r31-chain的producer-boundaries.json、actual-producer.json、
actual-policy-response.json、policy.log、runtime.log、portal.log、nas-binding-probe.json。
中央脚本/判据不由worker为了变绿随意更改，契约增量导致的fixture形状调整须保留原验证目标。
源码/计划本地Git提交；尚未推送远端或main。
