# 原W3：先修Jupyter URL链，再接已到的消费者字段

继续原worktree/分支，当前a424e14。CPU现有终端/VSCode已通过且用户验收工作区保留，不动现场。你的CPU Jupyter profile及14项模板过，但候选尚不能上线。

## Jupyter优先独立交，不等GPU或新镜像

1. W5实跑已证根/api/status=404，完整base_url/api/status=200；coder_app.healthcheck必须与实际base_url一致，并补消费者断言。
2. 不能只改healthcheck：Coder v2.38.7路径代理提取应用相对路径再转发，当前coder_app.url仍http://127.0.0.1:18888根，而Jupyter只在完整前缀服务。据此有上游路径不匹配风险。核对app URL的base路径、启动base_url、重定向、static、healthcheck、kernel WS这一整条链，给实际代理请求证据。参考官方固定源码 `https://github.com/coder/coder/blob/v2.38.7/coderd/workspaceapps/proxy.go`；不把直连Jupyter 9/9当官方代理通过。
3. 测试按实际模板token为空、绑定localhost、Coder owner-only保护；本机普通用户合成栈即可，不接现场。覆盖匿名/另一用户拒绝、owner可用、API/kernel WS；若工具不足说明具体缺口，至少给路径变换的真实请求证据，最后现场统筹验。
4. subdomain=true时base_url也需一致，不能声称只改flag就自动fallback。优先CPU同源，不新增DNS/网关/CA方案，保留0GPU/同Home/NSS/可信ID。

## 已有输入别再等

5. W1 ref早已明确：中央facts中cpu-dev镜像为lab.local/cpu-dev@sha256:2bfaec204cfe83e0b8bf8bdb451a0ebbb8660c93221189bc4535d3959421db76，工具路径在其HANDOFF。可现在交固定cpu-dev profile/新旧并存配置，不等CUDA；镜像未导入前不发布可启动。HANDOFF入口那句有错，保持现已验证tini→CA/NSS→coder_agent.init_script，不依错误文档删链。
6. W2 f27b74f的真实Constraints与 `contracts/r15-gpu-decision.example.json` 已到，绝对来源 `/home/jay1an/coder/worktrees/w2-round6-auth-evidence`。可立即做helper字符串输出→Terraform→PodSpec→Runtime最终约束消费，不用等W2资源泵全部完工。type_id不是硬件label，缺/错/冲突selector拒绝，GPU资源数量与可信count/显存/整卡一致，CPU兼容；别只交链路设计。
7. W2将明确硬件冻结策略和HTTP envelope，按小样例对齐；联调不等双方整批报告。GPU消费单独提交，不耽误Jupyter小修交统筹现场。

交 `docs/reports/W3-R15Q.md`，分Jupyter/profile/GPU实际完成与未测。无root/kubectl/真实账号/DB/Secret/private/Home/NFS/导入/网关写；不新worker或自动消息。
