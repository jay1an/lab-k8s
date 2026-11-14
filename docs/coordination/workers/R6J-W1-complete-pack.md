# W1：交完整可验的共同ref产物，不再减依赖

基线`coordination-round6-joint-review-v1`，先读ROUND6-JOINT和COORDINATOR-R6F。
原工作树干净后建`worker/w1-round6-joint`，保留旧分支/包。范围仍是deploy/platform、
deploy/candidate-artifacts和原有W1存储说明；不改他人代码，不新开worker。

已核验输入，现在可以直接使用，无需等root/统筹编译：

- Coder：`/home/jay1an/coder/snapshot-2026-11-13/server/coder-2.38.7/binaries/coder`，
  SHA `5f21f1f135757dc2e9fce89cc210819fe04db395ad00dcbd60b7fcaf05891859`。
- Terraform1.17.1：`/home/jay1an/coder/toolchain/bin/terraform`，ELF SHA
  `1eaecd79a92a0114d70017b5d5e274c12e5b4561d971ff0b5e24073cddd287dc`。
  统筹已按官方校验表重新核验zip，与此二进制一致。
- external2.3.4：`/tmp/tf-mirror/registry.terraform.io/hashicorp/external/2.3.4/linux_amd64/terraform-provider-external_v2.3.4_x5`，
  ELF SHA `4f91f29f3e9e870418b8c9531d891dc25490d14d5e1f35ecd4e8518413931ad1`，与官方zip内ELF一致。
- 两个官方zip和验证记录在
  `/home/jay1an/coder/development/target/review-round6-fixes/official-inputs/`：
  `terraform-provider-external_2.3.4_linux_amd64.zip`、`terraform_1.17.1_linux_amd64.zip`、`verified.json`。
  zip SHA与ELF SHA分开记录，不能混用。
- coder/kubernetes mirror：`/home/jay1an/coder/toolchain/provider-mirror`；external unpacked mirror在
  `/tmp/tf-mirror`。从两个来源组装自己受控的完整mirror，不修改共享缓存。
- Go：`/home/jay1an/coder/tools/go/bin/go`，各Lab模块都在共同基线，普通用户build已获授权。

必须完成：

1. 真实构建helper、Policy、Runtime、Resources，记录组件源码ref、Go/TF版本、ELF架构/SHA。
   不编译上游Coder。包包含全部三provider且模板完整init/validate通过；候选不能用
   `--require-providers coder,kubernetes`去掉external。允许不同镜像目录结构，但最终模板必须可用。
2. zip归档本身可以0644，provider ELF须可执行；用真实离线init后的provider行为验证，不靠
   “zip chmod0755”代替。输出包含文件模式/哈希/必需集合，改配置/缺helper/缺依赖/异常链接均拒绝。
3. 交**新的不可变包**并保持可验证；`/tmp/r6f-pack`当前provider zip执行位检查失败，保留为旧证据。
   包与README/manifest参数一致，补齐新mandatory参数的调用示例；更新manifest built状态与真实组件ref。
   镜像未构建可继续明确未构建，不要求用宿主socket构建或推送。
4. PVC统一`lab-coder-official/lab-platform-runtime`，PV claimRef同步；W3默认挂载不改名。
   说明控制节点local PV与UID1000只读权限，W3负责候选toleration；双方读回真实渲染的claim引用验证。
5. **真正实现**Coder DB恢复比较器。当前db-verify.py仍只有counts，文档增加“需比UUID”未完成任务。
   在合成隔离Coder库实际dump/restore后，比不可变users/workspaces/templates/versions/builds/files
   ID和关联、关键状态及密码hash摘要；相同行数换UUID/owner/template/build/hash必须失败。
   输出仅差异定位/摘要，不输出真实行/hash/凭据。真实PG18.6和备份仍不动。
6. 共享图景保持官方Coder镜像+只读包PVC；旧runtime镜像如保留，准确标注用途，不把构建未验证
   的旧Dockerfile当W3候选依赖。不要把普通build留统筹，也不以需要镜像导入为由停止文件包验证。

报告`docs/reports/W1-R6J.md`：源码提交后构建的精确ref、新包绝对路径、完整验证命令/退出码，
失败用例在副本中跑，正向包最后再verify，未完成项具体列出。root/集群写/真实恢复/宿主socket禁令不变。
