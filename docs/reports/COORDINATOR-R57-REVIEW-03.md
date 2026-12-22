# R57 第三轮中央验收 · 2026-12-22

在中央 97103afa 的临时副本 target/r57-inspect03 叠加 45f80b1d..4b52af9c、00edca6e..8b93cc3b，排除已合入的 0030、0032。W3、W4 沿用 310ce76b。未合入 W1、W2 产品增量，未开启单账号试点或更改生产。

## 证据

- 临时 PG16 的 Policy 套件含中央 contract02 回归，251 项通过。Terraform 离线 mock 32 项通过，W1 Python 7 项通过。内部路由及独立身份、摘要错配拒绝、CPU 数组、stop、Jupyter 保留回归通过。
- 上轮 joint02.py 的节点替身不返回新版要求的 ok，首次失败。中央 joint03.py 改用真实 W1 CLI、probe 和 node helper，把替身下移到 ctr。配合 W2 HTTP 和实际后台作业、W3 回环 HTTP、临时 PG 走小型 OCI 上传、检查、批准、准备、模拟 Coder 准入、公开及撤销。全部探针为真且单节点时通过，pending 与 ready 均 Jupyter=true。此结果不代表真实镜像已运行。
- QA_CASE=cpu 仅将 gpu_driver 和 torch 设为 false，普通 CPU 镜像在审核时返回 409。W1 将选配检查失败传给全项必过的 W2。QA_CASE=two 在单节点配置下未就绪，符合缺节点应拒绝的要求，但目前没有能配置第二台的分发入口。executors.py 传 --node，node_helper.py 不读取它，始终使用同一个配置和本机文件。
- 01 的 ctr images inspect --help 不支持 --platform，使用不存在的测试 socket 复现 flag provided but not defined。W3 的规范化归档不含 lab.local/personal 的名称，W1 import 未建立该引用。未连接计算节点，不能声称已验证实际 CRI。T4 probe 缺 GPU 设备注入及实际 CUDA 运算证据。
- 对 R54 本地产物生成函数 online.build 的两份模板副本执行 patch_main、terraform fmt -。CPU 解析通过，T4 行 1182 的 shell 参数被 Terraform 识别成插值，且用于判断是否插入 env 的字符串已出现在条件中，跳过变量声明，固定 /opt/py313 块仍无条件执行。render03.py 用合成副本复现这两个问题。
- lease03.py 在独立 PG 中重复批准已租用任务，第二次响应 200 且原 lease 失效。向 CommitPersonalImageJob 提供单节点集合及同样的回报，数据库租约仍为双节点，提交却返回 true。此为服务端存储层反例，非真实节点故障。

## 重放

在各自临时组合目录设置 Z 为绝对路径，C 为中央路径，提前设置临时独立 PG16 Unix socket 的 LAB_POLICY_TEST_DSN，勿用真实库。测试生成器依赖第三轮测试源码，若改动锚点请用等价测试保留断言。joint03.py 仅使用生成的小样本与临时凭据。

```bash
cd "$Z"
python3 -B "$C/scripts/review/r57/render03.py" "$C/scripts/review/r53/stage.py"
cd services/lab-policy
python3 -B "$C/scripts/review/r57/lease03.py"
go test ./internal/httpapi -run TestCentralLease03 -count=1 -v
QA_CASE=all python3 -B "$C/scripts/review/r57/joint03.py"
QA_CASE=cpu python3 -B "$C/scripts/review/r57/joint03.py"
QA_CASE=two python3 -B "$C/scripts/review/r57/joint03.py"
```

第四轮只需 W1、W2。缺节点负例仍须拒绝，另补两个独立节点执行端同时在线的正例。
