# R31N：公共NAS PVC的受控配额接线

共同基线中央`a3e04894d7a0955668fb83f953397898dc042959`；产品等同W5已验36bef60。操作包构建完成但NAS server dry-run发现真实配额阻断；读`docs/reports/COORDINATOR-R31M-DEPLOY-PREFLIGHT.md`。不部署或用人工Quota补丁绕过Runtime。

## 追加字段

bulk desired-state每个user增加`public_volume_claims: []string`，与admission Decision的同名字段使用同一份Policy服务端owner批准配置`LAB_PUBLIC_VOLUME_CLAIMS`。默认/缺字段/未批准owner为零额外公共claim；仅允许不重复的`models`、`datasets`，不接受路径、备份或任意claim。对外门户额度/个人Home容量不加这个值。

原有NAS清单每份公共PVC的`requests.storage=1Gi`；此值是静态NFS PVC的Kubernetes计账请求，**不是NAS目录真实容量或用户获得1Gi公共数据限额**。Runtime在既有Home/SSD计数基础上，为每份已批准公共claim增加1个PVC和1073741824字节的namespace requests.storage hard。

示例（无旧独立SSD、账号active）：

| Home容量 | 公共批准 | PVC数量hard | requests.storage hard |
| --- | --- | --- | --- |
| 1Gi | 无 | 1 | 1Gi |
| 1Gi | models | 2 | 2Gi |
| 1Gi | models+datasets | 3 | 3Gi |
| 100Gi | models+datasets | 3 | 102Gi |

Home的实际请求/硬限制、个人盘页面仍分别1Gi/100Gi；CPU/GPU/RAM/Pod额度及现有管理开销不改。继续保旧SSD相加规则、默认新用户零配额和停用账号安全语义，不因资源不足自动删PVC或文件。公共卷仍由统筹按既有预绑定清单创建，保持只读；不改为Runtime任意自动创建NFS卷。

## 实际链路与顺序

W2在Policy实际bulk handler产出可信字段；W3必须从policy.Client反序列化经controller.desiredUser映射到desired.User，再到project.quotaObject。不能只给renderer手填一个slice通过单测，或只改Decision同名字段。新输入校验不能变成可伪造的Pod标签/模板自报授权。

两原worker可同时开始；W2先交字段和实际序列化响应，W3最终消费它做闭环，独立做好未批准/1份/2份、旧Home+SSD及停用边界。双方通过合流后只给原W5短验这个新增链；不重跑旧R31全矩阵。worker无现场写/root/真实数据权限，统筹继续持有现场配额/镜像/模板发布。
