# R74 交互式工作区联网

2026-12-24，UTC+8。在 01 的中央工作树操作。

Runtime 按账号管理单独的 `lab-runtime-public-web`。只匹配对应账号的交互式工作区。启用账号获得公网 IPv4 TCP 80、443 出向访问，停用账号和关闭状态没有新增放行。已有 DNS、包源和 Coder 等内网例外保留。独立 GPU 任务不匹配，公网入站、VPN、代理和网关没有变动。

[地址排除表](../../services/lab-runtime/internal/project/web_exceptions.json)覆盖私网、节点、Pod、Service、运营商共享地址、链路本地地址、特殊用途地址和实验室公网 VPN 控制地址。参考 [IANA 地址登记表](https://www.iana.org/assignments/iana-ipv4-special-registry/iana-ipv4-special-registry.xhtml) 与 [Kubernetes NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/)。这是按地址与端口放行的策略。没有验证应用层协议、限制每人带宽或开启 SSH、UDP 和 IPv6。新增节点、服务网段或实验室公网地址时复核排除范围。

## 实测

- 先在验收账号临时授权，使用真实 CPU 工作区。HTTP、PyPI HTTPS、安装 idna 3.10、魔搭首页和 Gitee 的 Git HTTPS 远端读取均通过。GitHub 首次读取超时，01 对照直连 GitHub 和 Hugging Face 也超时。未使用替代代理。
- 先部署关闭状态，再开启。5 个启用账号生效，1 个停用账号没有授权。对比两个既有工作区 UID、重启次数及原有 24 条网络策略的 UID 与内容，前后一致。仅核对内网隔离规则，未对其他用户服务发起请求。
- 正式交互式 GPU 验收在 lab-t4-02 使用一张 T4，复测以上五项和 PyTorch 计算，结束后删除临时工作区并回收授权，4 张卡可用。真实试验没有修改学生文件。巡检 46 项通过。

## 操作

本次 CPU、T4 验收都调度在 lab-t4-02，lab-t4-01 仅核实策略和节点状态。提速切换后的停机复测发现[历史网盘副本影响额度释放](COORDINATOR-R74-DAV.md)，已修正并复测。若专用验收工作区已停止且等待清理，核对 `target/r74/web` 对应回执后，用 `python3 -IBu scripts/operations/r74/workspace_web.py cleanup --receipt 回执文件名` 继续清理。程序检查专用账号、模板、工作区名、构建和停止状态。

在 `academic` 版本暂停时使用 `python3 -IBu scripts/operations/r71/backend.py release academic-web-off`，再运行 `python3 -IBu scripts/operations/r74/workspace_web.py off`。恢复用 `python3 -IBu scripts/operations/r71/backend.py release academic`，然后执行下面的只读检查。关闭时需保留支持该开关的控制器直至所有放行已清空。原版控制器不会清理新增的策略。若发布版本已变化，请先核对[允许的相邻步骤](../../scripts/operations/r71/versions.py)。

```bash
python3 -IBu scripts/operations/r74/workspace_web.py verify
python3 -IBu scripts/operations/labctl.py doctor
```

需要真实验证时运行 `python3 -IBu scripts/operations/r74/workspace_web.py live`。可加 `--env gpu` 临时占用一张卡。仅限验收账号空闲时执行。上线前的 `pilot` 会在该账号命名空间临时创建一条规则，结束时清理。
