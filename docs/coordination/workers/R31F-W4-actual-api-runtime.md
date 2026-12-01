# 原W4 R31F：对接真实用量响应，修历史几何和刷新状态

沿用原树/分支，仅修本轮范围，保留并行改动，不新开worker/自动发消息。先读 docs/reports/COORDINATOR-R31-REVIEW.md 和 docs/coordination/R31F-SHARED-CONTRACT.md。中央R31未合流/未上线，现网仍R30K；用户B一个工作区正在运行，不得为了验证启停/重建它、操作真实库/Secret/个人文件/NAS。原单项测试已过，不重跑历史全矩阵/全量SHA，不root/部署/下载新镜像。复现脚本位于中央 /home/jay1an/coder/development/scripts/review/；在中央运行或使用绝对路径，可用--w1/--w2/--w3/--w4指定工作树（producer-boundaries用--source）。修订及报告做本地Git提交，不推main。

原3项UI测试通过，但中央把W2真实HTTP响应原样交给卡时崩溃：W2 gpus是数组，你读gpus.items.length；内存API usage_includes_cache也被你写成includes_cache。以W2更新契约为准，保持其gpus数组和新增gpus_status区分0卡/故障；LiveApi/类型/fixture/组件/实际调用一起对齐。不得只把fixture改成你想要的嵌套对象。GPU卡显示UUID/型号、显存已用/总量和利用率，不能只显示显存总量。

另中央复现：
- 100Gi PVC对应正常98.4Gi文件系统历史样本也被精确!==判成“更可能扩容前”。只有真正扩容前的证据才这样说，不能用文件系统大小不等于PVC证明扩容旧样本；无证据只说历史，保已过的1.9Gi历史不画当前bar行为。
- 有旧runtime但后续刷新错误时仍无限显示“实时观测”。保原时间，过期/刷新失败要表明上次观测，不假0/不续期。
- visibilitychange恢复与focus同时触发两次/me reload；温和合并并保持隐藏/卸载无定时请求。

补展开卡请求边界：每次请求的序号/账号/workspace/当前build（或对应当前快照）关联；隐藏/关闭/换号/新build使旧响应失效，不能只stop timer但允许旧Promise回写；恢复可见后旧请求不能盖过新结果。自己加延迟Promise的乱序/隐藏/换号测试，不重跑全部历史143项来代替这些目标。

复现：python3 scripts/review/r31-review.py --part portal（先policy生成实际响应；目前原3过、中央4失败）。中央测试中的嵌套gpus只为隔离刷新错误，不是正式契约；最终请新增经真实LiveApi→组件的原样API正对照，并按固定契约更新这一隔离用例的适配，判据不变。
UI可立即修历史/状态和fixture，最终等W2正式响应；只更新docs/reports/W4-R31F.md，不改W1/W2/W3产品或部署。
