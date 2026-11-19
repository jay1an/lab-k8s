# R16G验收：局部修复接受，剩余真实接线集中收口

2026-11-19（新加坡）。五份新报告实读，W1 7e235bc、W2 6ec56a8（产品314c231）、W3 0185130、W4 0b3cde2（产品2059529），W5为用户提交的中央报告。统筹从指定ref归档到`target/review-r16g/coordinator-2a5f1a39`，不用worker未跟踪文件作为产品；本轮无产品合流/现场读写/root/新下载/部署，原用户workspace/Home保留。

## 本轮接受，不重复返工

- W1 project继承/统一owner发布、保留用户manifest与空目录、多用户导出修复，在W5干净ref目标与82项证据范围接受；两旧FakeMount目标通过，但不扩展成真实适配器已保护全部挂载路径。
- W2原五HTTP目标通过，含sync失败可重试、活动任务、provision路由、改配置旧任务拒绝和首次同步时间；这些修复关闭，不再派同一五项。
- W3守卫真实依赖通过，统筹实际graph再次得到true；其原23项模板目标/准入按W5证据范围接受。
- W4管理员两交互与首次同步在0b3cde2干净ref通过，119项报告接受；当前页面修复关闭，等完整后端再联调，无需继续独立UI返工。

## 统筹补测：三个实际消费者仍未通过

### 1. 真实公开API创建任务→真实W1客户端/runner

实际HTTP handler＋独立随机PG，经管理员PATCH创建provision任务，再让实际Python SSDClient/SSDTaskRunner领取。返回路径已通，但仍`KeyError: coder_user_id`：W2返回owner_id/provision，W1读取coder_user_id/register，后续completed/failed与READY/FAILED、quota_bytes与effective_bytes、完整执行输入亦不一致。

本次任务由真实API创建，**revision=1**。W5进程链的revision=0来自其SQL合成seed，不能用来否定已过的配置代次修复；当前Report已比较数据库task/space revision，虽然尚未形成完整执行协议。真正阻塞是跨组件契约和缺执行上下文。原五目标关闭，不因SQL fixture的默认值重开。

[定点复现](../../scripts/review/fixtures/r16g-api-to-runner_test.go.txt)。执行器与文件在自有临时目录，内核/导出为fake；数据库finally DROP成功。只证明真实领取不可消费，不声称已完成开通/备份。

### 2. Runtime收到SSD配置后实际额度仍丢失

以真实policy.User（Home100GiB＋Ready SSD10GiB）走controller.desiredUser→project.UserObjects，实际ResourceQuota仍`persistentvolumeclaims=1`、`requests.storage=100GiB`，需要至少两卷、合计110GiB。User.SSD虽能decode，映射/投影没有消费，不是只等W2字段就能完成。否则Home已占满时第二个SSD PVC会被额度拦住。

[定点复现](../../scripts/review/fixtures/r16g-runtime-ssd-quota_test.go.txt)。没有访问真实Kubernetes。W3还需完成SSD资源/绑定观测消费者；W2负责DesiredState/Decide/admit/helper生产者，不能互相推回或把结构体存在当实现。

### 3. RealMount丢掉target，旧FakeMount修复未覆盖真实路径

对实际RealMount，只替换findmnt外部命令返回值。在注入target=/、UUID恰好与配置相符时，verify返回值没有target，register的条件`if target and ...`被跳过，仍创建目录并Ready。旧FakeMount负例能过，是它额外携带target触发了检查，不能据此把真实适配器保护关闭。

保留正例：独立数据挂载下的专用子目录（对应/data与/data/lab-ssd）应可登记。修复需区分mountpoint与storageRoot，验证真实target/UUID并排除系统根，不是强迫把整个/data当用户根；resize/status/backup也不能失挂仍操作或成功。此项是合成外部返回测试，**未证明现场发生了根盘写入；现有UUID检查仍存在**。

[实际适配器负例＋专用子目录正例](../../scripts/review/fixtures/r16g-real-mount-adapter.py.txt)。无需root/真实卸载或再请求同一盘点。

## 仍未交付的业务

W2报告明确承认：节点预算事务、节点/挂载/UUID与UID/project执行输入、自动同步main循环、真实SSD desired-state/admit/helper/Decision均未完成；这不属于“等待root”的事项。W1虽然新增once循环，尚未实际消费W2任务；W3虽然能decode，尚未投影第二卷/额度；W4真实接口联调随完整后端进行。

## 收口方式调整

由统筹定 [R16H任务/状态协议与职责](../coordination/SSD-TASK-WIRE-R16H.md)，字段不再各自发明。现在只给原W1/W2/W3同步任务；W2是业务主线，先交同协议可运行小ref后继续容量/身份/调度/生产者，W1对齐runner和真实挂载验证，W3消费明确字段补额度/卷/绑定。W4本轮修复关闭，暂不派。

原W1/W2真实开通与一次手动备份能回报后，再转发W5完整链提示词，不让W5反复只验同一局部用例。[提示词与明确发送顺序](../coordination/workers/ROUND16H-SSD-CLOSEOUT.md)。无需新worker，尚不向用户申请sudo安装。真实/data硬配额、NFS、跨节点/直RPC隔离与NAS仍需后续联合验收。

本机证据：`target/review-r16g/coordinator-2a5f1a39/refs.json`、`wire-review.log`及三份归档fixture；日志明确实际API生成revision=1、KeyError与随机库清理。其它两个目标输出见本轮工具记录，源码可重复运行。
