# R17K：两项必须修复，W1/W3并行

依据中央 `docs/reports/W5-R17J.md`；基线平台 `platform-abdc00ed`、W1 `de46fe8`。已过路径/阶段/调度等不返工，不重跑全树SHA。

## W1：现在做

从实际config生成unit的storageRoot、stateDir、NAS target、配置文件引用等路径，不能只动态替换NAS、其余写死默认值。ExecStart/ReadOnlyPaths/ReadWritePaths须与同一配置和安装目录一致。用 `/data/lab-ssd2`、`/var/lib/lab-ssd2` 等自有合成配置打印unit证明更新，再检查默认值保持；不启动systemd或写系统。

交新主机包/ref及 `docs/reports/W1-R17K.md`，先通知交接信息，不等待W3。

## W3：与W1同时做，最后消费W1新包

禁止把顶层一组uid/gid/project复制给两个owner。输入改为按owner的身份/额度记录（复用受保护POSIX登记，不猜UID）；两owner必须恰好覆盖批准集合。同backend下UID和project必须分别唯一；重复owner/UID/project或缺映射在生成前拒绝并清理旧绿色产物。不得改数据库约束来容忍共享身份。

生成计划使用每个owner自己的uid/gid/project和额度；由正常API生成各自space ID。合成正例采用独立身份和32/48MiB，原样执行计划到真实Go Policy+随机PG，要求两人注册/配置/读回均成功，UID/project/容量各自正确；不得手改body或用自制mock接收器冒充真实Policy。

最后冻结W1新包并同步SOURCES、HANDOFF、目录名/时间/安装说明。交新平台包和 `docs/reports/W3-R17K.md`；只做本轮增量，不重建未变镜像。

## W5：收到新包后复验

原样重放新registration-plan到实际Policy：两owner均成功且值正确；重复身份负例生成前拒绝。验证unit跟随非默认storageRoot/stateDir，以及新包来源/安装命令一致。交 `docs/reports/W5-R17K.md`。当前500是重复身份的结果，W2的友好错误码可后续单独处理，不扩大本轮。

顺序：W1/W3并行 → W3冻结W1新包 → W5复验。W2/W4暂停，无新worker/工作树。仅本机合成/自有随机PG finally DROP；不root/SSH/kubectl/真实库或Secret/实际data/下载/导入/部署，不执行报告中的安装/删除命令。
