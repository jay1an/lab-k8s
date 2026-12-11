# 发给 W5 · 首名普通成员及扩围联合验收

沿用现有 W5 工作树。从中央 `/home/jay1an/coder/development` 取 **R44 固定版本 `9c6e3442734a562943e4ab850f28c735767dbcaf`**，验收范围是首个校内普通 CPU 账号。对照中央报告 `docs/reports/COORDINATOR-R44-REVIEW.md`。W2 开通与 W3 最小准入在固定版，现网只读和服务端试算可由统筹协助。校外 VPN、常态出网、临时 GPU、Nextcloud 另有独立现场范围。

1. 在固定版本复跑 `python3 -m unittest discover -s deploy/coder-candidate/r44 -p 'test_*.py'`、`python3 deploy/candidate-artifacts/r44-member-admission/tests/test_member_increment.py`、`python3 deploy/candidate-artifacts/r44-member-admission/tests/test_apply_modes.py`。核对人用 session 与内部 Bearer 分开、公共与内部 URL 分开、额度 409 中止、CPU-only 预算、namespace readiness、个人盘申请与 API READY/PVC Bound 两级证据。
2. 重点复测 3 个 webhook 和 2 个 VAP 中 owner 列表顺序与 Runtime 不同的场景。验证默认只读、服务端 `--dry-run`、反向 UID 前置条件、部分应用后按实际旧值回退，并核对统筹的真实 4 对象服务端试算与原配置回读证据。现场执行由统筹负责。
3. 审查现场操作单。统筹在 W5 准备验收通过后才新建独立普通账号，验证同 UUID OIDC、普通成员权限、Longhorn Home Bound、CPU 启动、写测试文件、停止和释放、再启动读回。最后停止工作区，保留账号和个人盘。真实账号与工作区的证据在此阶段列为待现场。

交付 `docs/reports/W5-R44.md`，记录完整固定 ref、实际命令、结束状态和证据路径，给出是否可以开始首个真实 CPU 账号现场验收的结论。
