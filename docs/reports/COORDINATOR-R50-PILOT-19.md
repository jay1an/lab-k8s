# R50 正式单账号试点 · 2026-12-21

仅验收账号 r44qaabf396 的 r44-cpu-check。Runtime 22cf937f 已上线，Ready 1/1。用户执行的 01:35 UTC 启动与 01:37 停止均成功，检查时无残留 Pod、临时挂载或预留。原始终端输出未提供，双向读写以统筹独立复测为准。

- 01:41 UTC 指定候选版本和 01:44 UTC 仅发送普通 start，两次均使用同一候选版本。Cloud OIDC 写入 65539 字节，后端及 /exchange 摘要一致。工作区 dev 容器写入 65541 字节，Cloud 用户 DAV 读回摘要一致。探针文件移除，临时授权清退，工作区停止，两次均在 DAV 常驻时确认 Pod 消失、CPU/内存/工作区用量和预留归零。exchange_daily.py --fresh 通过。
- 随后 exchange_open.py --open 只为上述账号保留“我的实验文件”。新会话开通前 404、开通后 207 MGDNVCK，--verify 再次通过。唯一用户、无组、关闭分享。停机时仍能从 Cloud 访问。已登录的文件页和 Coder 工作区链接 HTTP 200，未进行浏览器界面验收。
- 从 https://cloud.lab.apple1ab.site/apps/files/files?dir=/我的实验文件 和 https://coder.lab.apple1ab.site/@r44qaabf396/r44-cpu-check 试用。选择普通启动。Coder API 的 outdated 为 true，因为公共活动模板仍是原版，更新可能失去 /exchange，原卷保留。只测试该工作区。身份禁用自动停写及自动清退尚未常驻，不扩大范围。
- 运维在 01 运行 python3 -IBu scripts/operations/exchange_open.py --verify 核对停止状态及 Cloud 挂载。--close 仅移除可核对的试点 Cloud 挂载和授权，不停工作区、不撤销后端凭据或删除卷。临时挂载试验要求目录原先不存在，常驻时不要重复运行 exchange_runtime18.sh 或 exchange_workspace.py --trial。
