# R57 第一轮中央验收

候选按中央 0e4877c2 导出，叠加 45f80b1d..b8b2c086、239d9cf1..275577ae、b7b15760..6638e8da、20dabeea..106b55db。W4 的 types.ts 相对中央基线缺少上下文，按原意补齐 ApproveRequest。候选目录 target/r57-inspect01。临时 PG16 仅 Unix socket，真实用户、集群和 NAS 未操作。

- 原套件 Policy 245 项、W1 runtime 4 项、Terraform mock 30 项、W3 15 项通过。门户类型检查通过，227 项通过，17 项跳过。上述均为本地结果。
- 加入 W2 HTTP → 真 W3 回环服务的 OCI 上传测试，创建 201、分块 200、完成 200，入库摘要与 W3 样本一致。Coder 身份是模拟的。未执行镜像。
- 新增 stop_personal，非空个人 ID 和 stop/start_count=0 导致 main.tf:472 前置条件失败。停止时 gate_enabled 为假，模板仍要求启动结果。另查 cli.py 仅 FakeExecutor，prepare 只写进程字典，读取本地目录，无 W3 下载、真实验证或缓存。render_r57.py 只打印判断结果。
- 在 W2 自带合成 HTTP 用例增加两个断言，均失败。用例直接把已审 a 摘要的行写成 b 引用并设 ready，准入竟接受。任务处仅校验前缀、允许空或超集节点，2 分钟租约与 5 分钟命令超时不一致，检查与写入分离。CPU 返回 gpu_type_ids:null，W4 validImage 明确过滤非数组。W2 读取列表时会用静态结果覆盖动态检查；W3 保持 verified 时重试运行失败会收到 409，旧 probe job 冲突不重新入队。
- 仓库路径静态核对。W4 创建后等待，W2 仅 PUT 和 GET，W3 仅 complete 或 retry 才解析，W2 complete 仅支持 upload。W3 额外开放按摘要不带对象 ID 的内容路径。W4 的个人卡片链接只带 pool，创建页默认选官方项。
- 复测工具 scripts/review/r57/ 针对第一轮固定源码，仅复制到一次性候选。把 stop.tftest.hcl 放模板 tests 后运行 terraform test -filter=tests/stop.tftest.hcl。Z 指向候选绝对路径，LAB_POLICY_TEST_DSN 指向独立临时库，从候选 services/lab-policy 执行 python3 -B <中央>/scripts/review/r57/bridge.py，再运行 contract.py 和 go test ./internal/httpapi -run TestR57CombinedContract -count=1。生成测试不放入生产树。

## 已独立合流

ef83d122 包含 W2 00edca6e、W4 4dc0300d 和 0b1a7856，以及 W2 ccf17611 中仅 0030/0032 历史迁移重放保护。单独测试时旧迁移回放遇重复列，纳入保护后独立组合 target/r57-independent01 的 go test ./... 244 项通过，门户类型和生产构建通过，205 项通过、17 跳过。已逐文件比对合流的 14 个文件与通过版本。未部署。个人镜像及新表 0033 均未合流，未进入单账号试点。下一轮只合个人镜像增量，勿重复套用 R56。
