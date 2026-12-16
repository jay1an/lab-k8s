# W1 R46：私有论文资料包接收、校验、备份与恢复

- 工作树 `/home/jay1an/coder/worktrees/w1-platform-storage`
- 起点 `0b5dd6c7`；源码提交 **`2abf57e3`**；本报告另行提交
- 仅新增 `deploy/platform/nextcloud/paper_archive/` 与本报告；未改旧接收器、应用、中央或现场

## 1. 变更路径与复跑命令

```text
deploy/platform/nextcloud/paper_archive/
  archive.py      queue 消费、manifest/路径校验、原子归档、回执/事件/索引、校验与重建
  backup.py       独立备份适配器、域检查、快照回读、保留与恢复
  export.py       授权版本清单批量导出
  cli.py          独立 CLI（cycle/verify/rebuild-receipts/export/backup/restore）
  README.md       接口、部署、备份、密钥引用、保留、恢复与回退前置
  fixture/        W2 无敏感样例 manifest 与使用说明
  tests/test_archive.py
```

```sh
cd /home/jay1an/coder/worktrees/w1-platform-storage
python3 -IB -m unittest discover -s deploy/platform/nextcloud/paper_archive/tests -p 'test_*.py' -v
python3 -IB deploy/platform/nextcloud/paper_archive/cli.py --help
python3 -IB deploy/platform/nextcloud/paper_archive/cli.py --archive-root /tmp/archive --queue-root /tmp/queue --cycle
python3 -IB deploy/platform/nextcloud/paper_archive/cli.py --archive-root /tmp/archive --verify
```

实测：`Ran 7 tests ... OK`；`--help` 退出 0；`git diff --check` 通过，提交后 `git status --short` 无未提交改动。

## 2. 实测结果

1. **归档**
   - 嵌套中文目录、空目录说明（保留并列入元数据）、两个论文相同文件名、论文版本 2/导师改派、
     首版 number/archiveYear 保持不变、旧版本保留、周期 verify 通过。
   - 同内容重放返回 idempotent；重复版本不同内容、重复编号、损坏文件、symlink、路径穿越、
     大小写/中文 NFC/NFD 冲突均拒绝且不覆盖旧版/不写成功回执。
   - 断电模拟（rename 失败）无回执；重试成功后删除回执/事件并运行 `--rebuild-receipts`，回执
     可重建，archive verify 通过。
   - 两个并发实例被锁串行化，一次 archived、一次 idempotent。
2. **备份/恢复**
   - 目标缺失：backupStatus=`unverified`，未创建目标目录。
   - 相同失败域/相同存储设备：`unverified`。
   - 显式临时双根模拟：`simulated`（不是生产 verified）；快照包含 8 MiB 文件；恢复后逐字节
     一致且恢复副本自身 verify 通过。归档状态和备份状态分开记录。
3. **导出**
   - 按明确 `{paperId,version}` 清单导出，输出文件、manifest 摘要和字节一致；未归档/不存在的
     版本拒绝；不提供任意路径或单文件下载接口。
4. **大文件实际规模**
   - 自动化测试使用 8 MiB 文件验证流式 SHA-256/复制/备份/恢复；没有把整文件读入内存的代码。
     8 MiB 是本机测试规模，真实大文件吞吐/磁盘满/断电仍需现场与更大文件验证。

## 3. 接口与约定

- 消费契约队列 `<queue>/<paperId>/v<version>/{manifest.json,files/,READY}`；READY 严格等于
  原始 manifest 字节 SHA-256 加换行；queue 不被删除或修改。
- 归档根布局：`by-year/<archiveYear>/<advisorUid>/<paperId>/v<version>/`（原相对文件树 +
  `_归档说明.txt`、`_归档元数据.json`、`_归档清单.txt`、`manifest.json`）；独立保存
  `manifests/`、`events/`、`receipts/`、`index/`、`numbers.json`、`failures/`、`staging/`。
  回执字段按 schema=2 契约：paperId/version/number/manifestSha256/archivedAt/fileCount/totalBytes/
  status="archived"；回执文件 0440。只读回执视图可由部署把 `receipts/` 绑定到
  `/paper-receipts-v2/`；本实现不创建或修改旧 `lab-papers-v1`。
- 校验约定：schema=2、paperId 32 位小写十六进制、number 的年份等于 archiveYear、首版 year/
  number 跨版本不变、新版本必须大于最新版本、owner 不能自审、人员简表 uid/name/login 必填、
  approvedAt 必须带时区且不能超前、metadata 必须为对象、files 非空；路径必须 NFC、无大小写折叠
  冲突、无穿越/链接/特殊文件、不得使用保留的 `_归档*` 或 `manifest.json`。
- **接口差异/额外严格点**：实现还保持空目录并在元数据中显式列出；对源文件 hardlink 也拒绝；
  approval 自审和必填姓名的校验需 W2 manifest 满足；如 W2 约定要求不同，应在合流前对齐，
  不应弱化 W1 的路径/回执安全边界。
- 失败记录写在 `failures/<paperId>/v<version>.json`（不写成功回执）；失败修订后可重试同路径。
- 备份适配器是独立模块，接受显式 archive/backup failure-domain 和可选 key reference；同一
  目录之外的独立性不由代码擅自假定。目标缺失、未证明不同域、同 st_dev 时返回未验证；唯一
  `simulated` 路径用于临时双根测试，报告不会把它当现场异机备份。适配器只记录/校验 key
  reference 路径，本身不做加密；生产密钥管理/加密由部署目标承担（详见 README）。
- 授权批量导出只接受 `{paperId,version}` 列表，先验证回执/字节再生成临时目录与摘要；不开放
  任意路径。

## 4. 合流依赖与现场未覆盖

1. W2 必须按契约产生完整 queue（manifest/READY/文件）并完成真实审批；本包使用无敏感 fixture
   与合成 manifest，未接真实 Keycloak/Nextcloud/W2 队列。
2. 现场需要 W2/Nextcloud 挂载 queue、只读 `/paper-receipts-v2/`、归档 root 与备份独立挂载、
   最小权限 UID、定时器及锁；本包未安装 timer/改中央服务，未证明真实 NAS 文件系统/断电/
   满盘行为。
3. 真实独立备份设备/加密密钥引用/异机恢复尚未核实；测试为同机临时双根模拟，明确不是
   off-site 成功。密钥引用在适配器中只是元数据，不读取密钥内容，也不提供传输加密。
4. 未做真实大规模（超过 8 MiB）、现场并发进程/多计时器、跨年真实版本和 W2 与 W1 的端到端
   （W2 真实 manifest 中 name/metadata 字段）复测。
5. 旧 `lab-papers-v1` 接收器未改、未迁移、未删除；与旧版并行和回退需要中央合流窗口验证。

## 5. 回退

- 停用/不启用 W1 新归档 timer，保留新 archive root、queue 和旧 `lab-papers-v1`；旧服务继续只读
  保留，不删除用户文件、既有档或回执。
- 新归档失败不改旧接收入口；已生成的 only-new-version 文件和回执可独立保留/核验；不可覆盖旧版。
- 备份恢复只创建新目标并通过校验后原子发布；回退恢复时禁止覆盖现有 archive root。旧服务
  回退不依赖本包，仍沿用旧接收器。
