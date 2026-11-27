# R24：写入修复、磁盘说明、Coder风格中文界面

**验收更新：** W3已通过并已上线同模板新版本e283bcd3…，创建参数中文且无Scratch；
Runtime修订尚未发布镜像。W4主题可读性和核心中文未过，只发原W4的R24F提示词，
W3/W1/W2/W5无新任务，不重复下方最初并行派工。见 `docs/reports/COORDINATOR-R24-REVIEW.md`。

2026-11-27，用户提出Scratch残留、r22a不能写dev、磁盘概念不清及UI改版/中文化。
统筹仍只指导/验收/集成与授权现场修复，产品永久改动交原W3/W4，**无需新worker**。

## 已查明并修复

正常r22a HTTPS会话+官方CLI，实际UID/GID=31011，Home `/home/r22a`：
根目录root:root 0777可写、文件系统非只读；dev为root:root 0755、空，111不存在。
因此是子目录权限问题，未发生盘满/未挂载。统筹以普通r22a权限保留空旧dev、建立
31011:31011 0700新dev；a1写入fsync，a2共享读并追加fsync通过，独有探针已移除。
空旧目录保留为 `.dev-before-r24-100cb4610ab14f50aacb6c44fd89da69`，没有用户文件迁移/删除、
没有sudo/chown/递归权限修改，没有工作区启停。可在编辑器重试保存，必要时刷新目录列表。
工具 `operator/repair_empty_dev.py` 为本次特定空目录操作，**不要为验收重复执行**。

证据 `target/review-r24/{before,owner-permissions,dev-contents-observation,dev-repair-result,storage-topology}.json`。
HomeInitPod把PVC挂/home且没有workingDir，镜像默认工作目录可能创建root子目录；此为待W3
进一步验证的原因，不把推断当复现。根0777的长期收敛也需限定存储权限设计，未声称本次解决。

## 当前存储准确口径

| 项目 | 当前实际情况 |
| --- | --- |
| 用户入口 | `/home/r22a` 就是个人虚拟盘的挂载路径，Home不是另一份NFS盘 |
| 当前容量 | r22a为1GiB试验卷，r22b为2GiB；未自动调成100GiB，扩容以管理员批准的PVC容量为准 |
| 物理副本 | r22a Longhorn卷 `pvc-c982d44d-3c1f-4f5c-86bf-b2be0574947e`，单副本位于t4-01 `/data/longhorn` |
| 多实例 | 同一用户a1/a2跨节点通过Longhorn RWX共享同一卷，不各占一份容量 |
| NAS | nas-main指向192.168.1.201的`/nas/longhorn-backup`，整卷快照增量备份，非日常Home盘 |
| Scratch | 两实例scratch_gib=0，实际无/scratch挂载；表单遗留data coder_parameter仍显示，应移除 |
| 用量未知 | 两实例仍旧e443版本，无新metadata；不是实际已用0，也不能据此称盘不可用 |

Policy params.Spec对缺失scratch参数已兼容0，显式非0仍拒绝；无W2协议前置。
本轮不启用/scratch或旧/work个人盘分支，不重做NAS/旧存储矩阵。

## UI源码审查与方向

当前样式与结构层面：说明段落和状态卡过多，重要数字/动作层级分散，参数页与门户术语断层，
字体/间距/明暗风格与Coder不一致。尚无本轮真实浏览器截图，不把源码审查写成视觉验收。

用户已指定Coder风格，按该方向完成本机可预览候选后联合验页面：

- **产品**：实验室成员管理开发工作区、资源额度、个人磁盘，管理员处理账号与审批。
- **性格**：克制、明确、工程化。
- **世界**：Coder开发工作台；默认石墨中性深色、细边框，中文系统字体，统一输入与按钮。
- **重点**：工作区状态/配置行与真实资源占用条，色彩只表达状态/主操作，不做装饰大图。
- **细节**：节点/GPU型号和规格用对齐的等宽数字，已分配与实测用量清楚分开。

用户提供的[unslop](https://github.com/heydamir/unslop)已按限速官方直连安装于
`/home/jay1an/.codex/skills/unslop`，下轮可自动发现，本轮已直接读主文/signs/tokens。
设计流程参考Damir Sokolovsky的unslop，CC BY4.0；复制/适配保留归属，产品不塞技能流程。
用户已明确授权常用Coder前端中文适配，既有不维护完整上游Fork的方向仍保留：
官方后端/Agent/CLI固定，模板中文由W3完成，常用UI外框适配由W4完成，未覆盖英文列清单。

## 派工顺序

现在同时发原W3 `R24-W3-template-storage.md` 和原W4 `R24-W4-coder-style-zh.md`。
W3先交中文参数小ref供W4最后对齐，不互等开工；W1/W2/W5暂时无新任务。
统筹随后验收根因修复/新tar/中文适配/页面候选，再准备准确发布步骤；worker均无现场写权限。
现有a1/a2保持运行，未来更新模板重启仍须用户择时，不沿用旧trial全stop。
