# R39C · 单卡门户更新包就绪，多卡复核

中央合流 `cb362c0`，W2 最新 `b0473fa`，W4 最新 `9c18615`。现网仍为 R38。

- W4 跳转修订通过。已将其申请页改动回移到单卡版本，审批请求仍沿用 R38 接口，明确显示「当前每次申请 1 张整卡」。整页点击、提交、不带 CPU/RAM 及原申请合计 6 项通过，最终文案版的导航与申请复测 5/5。门户生产构建来源 `620c193`，无演示数据。镜像包 `target/prepare-r39-portal/`，导入与服务器试算通过，待现场导入一张镜像。
- W2 的账号硬上限及未来授权重叠两个原复现已通过。额外验证发现，当账号硬上限为 4、旧工作区还占 1 张、新授权同时限 2 张时，当前仍会允许再启动 2 张。授权余量接口的 `remaining_cards` 仍只从同一 Grant 扣减，门户也尚未读取该接口。证据 `target/review-r39-coordinator/r39c-policy.log`。

## 操作员 · 导入单卡门户

```bash
sudo python3 /home/jay1an/coder/development/target/prepare-r39-portal/tools/import_portal.py --execute
```

镜像进入 `lab-control-01` 的缓存后，由统筹更新门户和复测页面。该包仅含门户，兼容现网 Policy、CPU 模板和标准 GPU 单卡版本。

## 转发给 W2 与 W4 · 多卡余量

以中央 `cb362c0` 为基线。W2 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence` 让准入与创建页共享按账户、按池的累计余量。旧工作区仍占的卡也纳入新授权，现有账号硬上限与当前授权张数同时成立。例见 `target/review-r39-coordinator/r39c-account-bound_test.go`。最小输出含池、授权上限、账户硬上限、该池占用和预留、有效剩余；一种等级的额度或占用不能抵扣另一等级。复测旧占用、超授权、超硬上限、正常释放、计划重叠及既有授权。

W4 `/home/jay1an/coder/worktrees/w4-round6-joint` 消费 W2 的按池有效余量，模板与型号容量继续共同限制创建卡数。可先写页面样例，联调等待 W2 的实际响应。验证剩余 0/1/2、有效授权、停后刷新以及已有资格直达。最终版本交 W5；现网控制服务及试点双卡仍待验收窗口。W3 本轮无需修改。
