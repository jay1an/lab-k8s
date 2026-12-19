# R50 第五轮 · 完整准入联调阻塞

2026-12-19。中央 96ff1681，W1 478bf955、W3 fcd3fc78、W4 abaf7a33。保留 W1/W4，等待 W3 修订后再合流。未部署集群对象或启用交换区。

## 复验范围

三个提交区间 git diff --check 通过。W1 六组测试和 systemd-analyze verify 通过。Runtime 全包 Go 通过。W4 Go 及 Python 18 项通过。原 bash scripts/review/r50/combine.sh 9/9，但 DAV 旧用例未配置 ExchangeDAVImage，只走了部分检查。W4 Cloud NetworkPolicy 通过 kubectl create --dry-run=server。未实际加载初始化镜像或运行正式账号。

新增 bash scripts/review/r50/pilot.sh 以三棵树各自 HEAD 归档到临时目录，取 W1 生成的 PVC、初始化 Pod 样例及 W4 DAV Deployment。只把合成 owner UUID 替换为 W3 的 fake API 测试账号，使用 pending 和 ready 两种模拟命名空间，配置两个可信镜像，经过 Handler.Review。无集群写入。

| 场景 | 实测 |
|---|---|
| 正常 pending PVC | 放行 |
| 将 PVC 的 lab.example/generation 从 1 改成 2 | 错误放行 |
| W1 初始化 Pod | 403。约定为 lab.example/generation，W3 读取了 DAV 专用 lab.example/exchange-generation |
| W4 DAV Deployment | 403。Pod 指定绑定 UID/GID 31011，容器继承。W3 强制容器重复声明 |
| 清空 ExchangeDAVImage | 错误放行，跳过模板校验 |

仅为定位，在临时测试副本增加标签别名并重复写容器 UID/GID 后，三个正例全部通过。正式验收继续读原样清单。两个负例须独立拒绝。

## 集群侧

W3 的 deploy/lab-runtime/r50-exchange-pilot/webhook.yaml 通过 kubectl create --dry-run=server 复现 invalid argument to has() macro。has(object) 无效。临时改为 object != null 并对 oldObject 对称判断后，服务端编译通过。仅证明语法，仍需 DELETE、UPDATE 语义测试，特别是 object 为 JSON null 时。现网工作负载 webhook 对 Pod 仅 CREATE/UPDATE。候选 Role 对命名空间内 Pod、PVC 的删除没有名称限制，与其依赖的受控清理条件不符。现网 runtime 身份可 get PV，候选发布者仍不应具备 PV 写权限。

[W3 单人修订](../coordination/workers/r50-exchange-06/W3.md)。下一轮重放完整清单和负例、重新做服务端预检及现有回归。
