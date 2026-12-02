# 本轮复核：GPU可进节点准备，迁移控制已合流

2026-12-02，新加坡时间。用户已回传只读主机盘点；W2/W3 R34G及W5 R33K报告已读并保存。

## 现场元数据

管理员旧Home确实为空（包括隐藏文件），UID/GID10000、0700；旧备份21个文件，表观243098字节。原输出已按用户终端来源保存，不把它说成统筹取得root后独立扫描。后续改用限定的空盘切换方案，保100GiB/账号/角色，不做不必要的文件复制。

只读刷新确认：3节点Ready、每compute可分配2卡；Longhorn只有两compute的`/data/longhorn`可调度，正式Home class使用nas-main。Policy中的旧管理员Home为READY/legacy空backend、100GiB、未初始化；**home_identities尚无该owner行**。联合步骤已要求通过正常storage接口先登记10000:10000/r8-admin，避免新卷初始化再卡住。

## W2/W3原目标已通过

W2 99f083c/0f6e424、W3 4405012/d5523f8连前序小提交已安全合流中央e5d52ac。worker组合和中央实际运行 `r34-migration-review.py --abort-boundaries` 均 **6/6 suites pass**：原迁移门控/任务/owner/审计/只读、实际CLI→adapter、错PV不解除门控、中止后open task=0且可重试。自有库/PG已清理。

W3原plan测试通过。现在对这次空目录使用`deploy/candidate-artifacts/legacy-nas-r34/admin-empty`的受限配置：真实Volume、canonical PV/PVC、NAS备份目标和owner标签已接齐，Volume/PV server dry-run过；无过渡PVC/200GiB配额修改。**非空通用复制不由本次试点批准**。当前没有创建卷、切换Home或删除账号/文件。

## W5 GPU验收结论与两条阻断处理

W5报告中的镜像功能结果接受：UID31011/31012、tini/NSS、Python/Notebook Torch、Jupyter/code-server HTTP均过；其独立runc报告根mount为ro，补齐了此前只验证DAC的边界。原W5报告/探针原样提交357894e，没有代改其结论。

1. metadata非登录PATH：相同R32H归因曾关闭，本轮再次按实际Pod启动尾复测4/4。模板在Agent init前已经export `/tmp/coder-bin`，真实安装后直接执行metadata命令返回JSON；省略bootstrap的负对照仍失败。W5只在镜像/清空环境中未找到命令，不足以说明实际模板缺入口。源码与GPU冻结ref无差异，不再为此重派W3或重做模板。
2. OCI引用：Buildah缓存的Docker manifest与OCI导出manifest不同，config相同。新增 `r33k-containerd-reference.py` 在独立普通用户containerd中，实际导入完整OCI（不unpack、不用宿主socket）后，**c652固定引用可解析、config匹配**，耗时97.58s。该临时缓存/进程已清理，无节点导入。这关闭离线可解析疑问；真实节点仍必须正常import再检查，不能把这一前置步骤当产品损坏。

GPU候选可进入节点准备，不需W1/W3再修GPU或重复W5整批验收。真实T4计算/分配/回收仍属联合现场。一个镜像的compute-only导入包已准备，源码入口`r33-gpu-pilot/host_import.py`复用已用过的导入逻辑，归档metadata/错误主机拒绝已检查；未实际导入任何节点。

## 下一步

原W1–W4本轮无新实现任务。只给原W5一份R34空盘迁移控制/清单短验；可与用户两compute镜像准备同时进行，互不依赖。W5过后统筹再准备Policy更新和受控空盘切换执行包。

旧成员/试验删除、旧备份转NAS和旧地址服务停用继续按已批准顺序，尚未执行；r22a/r22b盘/现有工作区、CPU模板和全部角色保持。没有新的root/实际数据库写/工作区启停。小轮本地提交，不推远端。
