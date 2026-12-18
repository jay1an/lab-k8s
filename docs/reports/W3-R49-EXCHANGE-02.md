# W3 R49 交换区第 2 轮

## 提交与范围

| 项目 | 值 |
| --- | --- |
| 起点 | `36a48908` |
| 源码提交 | `9ce60b55` |
| 报告 | `/home/jay1an/coder/worktrees/w3-round6-joint/docs/reports/W3-R49-EXCHANGE-02.md` |

只修改 `deploy/coder-candidate/r49/access/` 及本报告；未改中央验收测试、正式模板、
Nextcloud 配置、集群、NAS、Policy、真实账号或用户数据。

## 修复

- 分片总长度必须等于声明数据长度；不完整分片、摘要不一致在发布前拒绝，并清理
  隐藏临时文件。新增可选 `expected_sha256` 校验，保留原公开调用兼容。
- 上传逐块重新核对当前绑定授权；写完、fsync 前和原子发布前再次核对。上传中途
  `disable`/generation 变化会拒绝，不发布、无残留可见文件。
- 写入使用短写循环；发布使用 `os.link` 原子创建目标，已存在目标时检查内容：
  相同内容幂等、不同内容冲突，绝不先用 exists 再 replace 覆盖。
- 改名改为原子 hard-link 后 unlink 源；目标并发出现时拒绝覆盖，源保留。
- 存储根/父目录并发创建处理 `FileExistsError`，不因并发首次访问失败。
- `ExplicitTransfer.export`/`import_from` 必须显式传入文件选择，未选择直接拒绝；
  导出/导入路径限制在授权本地根内，拒绝父级符号链接、悬空链接、文件符号链接、
  隐藏未完成文件和穿越路径。已验证导出和导入两侧。
- POSIX UID 范围统一为 `1000..2147483646`，0/99/999/2147483647 拒绝。
- 保持默认关闭、`workspace_plan` 的本人预绑定 claim、`/exchange` 路径、无
  `emptyDir` 回落、Nextcloud 服务端凭据/关闭分享和合成契约字段。

## 测试

本树候选目录：

```sh
cd /home/jay1an/coder/worktrees/w3-round6-joint/deploy/coder-candidate/r49/access
python3 -IB -m unittest discover -s tests -v
```

结果：

```text
Ran 15 tests in 0.026s
OK
```

覆盖原有 11 项回归加：短分片/摘要不一致、上传中途撤权、并发同名上传、并发改名
目标冲突、未选择文件拒绝、授权目录外路径、父级/悬空链接、UID 边界和短写安全。

中央组合复测（本地提交后）：

```sh
bash /home/jay1an/coder/development/scripts/review/r49/combine.sh \
  Joint.test_handoff Joint.test_partial Joint.test_select Joint.test_stop_during_upload
```

结果：

```text
test_handoff ... ok
test_partial ... ok
test_select ... ok
test_stop_during_upload ... ok
Ran 4 tests in 0.060s
OK
```

`git diff --check` 通过。测试只使用随机合成存储/UUID、临时目录和进程内适配器。

## 模拟范围与未验证项

- 真实：临时目录中的 Python 写文件、短写循环、原子 `os.link`/rename、锁内授权
  检查、unittest 并发线程。
- 模拟：合成绑定、两个用户、workspace/Nextcloud 端点；没有真实 NFS、Kubernetes、
  POSIX UID/root squash、NAS 导出、真实 WebDAV、Nextcloud `files_external`、OIDC
  或服务凭据。未证明当前 NAS 两个 UID 都映射 99 的现场问题已修复；W3 只在合成
  契约中拒绝 99，真实隔离仍需 W1 的独立导出和 UID/root/path 证据。
- 未等待或修改 W1/W2 实现；本次组合脚本只跑任务指定的四个 Joint 用例，不把其余
  未执行用例或模拟结果写成现场验收。真实联调等待 W1 隔离证据和 W2 外部存储契约。

## 合流依赖与回退

- 依赖 W1：独立 NAS 导出保留不同普通 UID、root squash、单用户目录、禁止工作区
  直达 NAS 存储端口、配额/备份/恢复证据。
- 依赖 W2：本人绑定、Nextcloud 外部存储/WebDAV 生命周期、服务端凭据、刷新和撤权
  契约。固定版本联合验收前默认关闭，无法保证隔离时只使用显式导入导出。
- 回退撤销 `9ce60b55` 和本报告提交；没有修改现有模板或生产资源。若以后产生私有
  测试状态，仅清理本候选临时目录，不删除真实 NAS、工作区、Nextcloud 或用户文件。
