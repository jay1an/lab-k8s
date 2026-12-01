# R31M：控制镜像已备，公共NAS的Namespace配额仍阻断

2026-12-01。W5-R31L源码准入验收已接受；统筹准备真正部署输入后发现新的运行配额缺口。本轮未导入/发布/改Quota/创建PV或PVC/上传模板/挂载NAS，没有用户工作区动作。

## 已完成

- 本机包`target/prepare-control-r31m`，构建来源`a3e04894d7a0955668fb83f953397898dc042959`，相关产品与验收冻结36bef60相同。
- 复用缓存构建Policy、Runtime和Portal三镜像，约177.6/173.3/21.5MiB，未下载。最初两个Buildah参数不兼容已修正；失败本机目录另存，没有请用户操作。
- 正式Portal build/typecheck及正式包检查通过，metadata为production、fixture=false、dirty=false、source_verified=true。
- OCI平台/USER/来源/准确引用默认检查通过；三个控制Deployment的image-only server dry-run及check通过。发布顺序固定Policy→Runtime→Portal；模拟四项检查通过（顺序、错误导入数量不写、首项失败停止、check不发布）。
- 最新现场3节点Ready、20PVC、0运行工作区，三控制服务原版本保持。
- 两计算节点都已登记NFS CSI。A/B owner Namespace已核对，4PV/4PVC清单和33文件模板源码包已备，仅本地文件，未发布。

## 实际NAS预检失败

对真实A/B Namespace执行8对象清单的`apply --dry-run=server`：4份新增公共PVC均被ResourceQuota拒绝。典型原因：

```text
models/datasets is forbidden: exceeded quota: lab-runtime-budget
requested: persistentvolumeclaims=1,requests.storage=1Gi
used/limited: persistentvolumeclaims=1
```

A当前Home请求1Gi，Namespace存储hard也为1Gi；B为100Gi，hard也为100Gi，PVC数量均1。Runtime `project.quotaObject`目前只为Home及旧独立SSD计数；Policy虽然在admission Decision带`public_volume_claims`，bulk desired-state仍没有把同一份owner批准传给Runtime，controller/desired/project也没有贯通公共PVC计数。因此仅规则允许只读models仍不能实际创建挂载。

这是部署预检的新缺口，不否定W5限定准入链已过，也不能把控制镜像预检通过说成NAS已可用。不能手改现场Quota（会被Runtime回写）、删除存储hard、默认给所有人额外PVC或提高个人Home额度解决。

## 唯一追加分工

- 原W2 R31N：将同一服务端批准列表加到bulk desired-state每个user的`public_volume_claims`，默认空，不跨owner，不改变用户额度。
- 原W3 R31N：贯通真实client→controller desiredUser→renderer，对批准的每个公共PVC加入1份PVC及其固定1Gi请求的Kubernetes计账空间，保持Home/SSD与计算额度。Home容量保持不变，不给NAS伪造硬限额。

两份可同时发送；W2先交实际desired-state字段与响应，W3可先做投影，最终联调等W2。W1/W4无活，W5在两方合流后仅验新配额链，不重复已过准入/前端/CLI。

`target/prepare-control-r31m/HOLD.json`记录阻断；当前包保留，暂不让用户导入或发布，发布器遇到HOLD会拒绝。两方修完后统筹重新冻结统一包，只要求一次必要终端操作。NAS实际挂载/目录权限仍留联合窗口。

证据：本机包内`PLAN.json`、`images.json`、`contexts/lab-portal/html/build-metadata.json`、`nas/preflight.json`；新QA日志`target/review-r31l-acceptance/{w5-public,release-guards}.log`。无全包SHA审计，本地Git提交不推main。
