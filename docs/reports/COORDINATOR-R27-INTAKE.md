# R27 用户反馈：资源文案、Jupyter入口与管理员身份

2026-11-28，新加坡时间。用户已创建blush-mollusk-13，IDbed3deb4-e618-4b2b-86f4-5e4022e4d9aa。
正常r22a HTTPS会话与只读K8s核实：新793165ff版本、环境cpu-dev-diagnostics-r26、原生9dac镜像、
t4-02上的Pod Running/Agent connected、VSCode app healthy。CPU requests/limits均2，memory均4Gi；
这是真实配置，不是当前实际消耗。未执行Pod中的命令或修改用户目录，没有启停工作区。

源码WorkspacesPage的“已分配”整行只是固定说明，没有第二个数值字段。原W4整理为一组
“资源配置”与辅助说明；实时用量未接，不能造0或混用节点指标。本轮不扩展采集后端。

Coder agent apps只有code-server，Policy Jupyter连接返回not_configured/app_not_configured，
符合仍为false的全局开关。软件已装但未创建Coder app，不是用户环境选错。
原W3按受控环境能力接新环境Jupyter，旧VSCode环境不显示；无需重建/导入工作区镜像。
两份提示词可并行、无依赖，不新worker，不自动发消息；W1/W2/W5暂无新任务。

正常管理员OIDC登录已验证Lab管理员角色。凭据只通过用户请求的聊天回复提供，不写入Git。
证据存本包evidence/blush-review.json与blush-pod.json。此轮只读取现场，不发布改动。
保持三份当前运行的用户工作区、全部个人盘/文件、预算、.kube、W5未跟踪报告和旧路由。
