# 原 W4 R26：退出页主题与CPU池字段

继续 `/home/jay1an/coder/worktrees/w4-round6-joint` 原分支，安全同步中央最新已接收源码，
保留未跟踪QA。沿用已确定的Coder石墨中文界面和unslop，不再改版；无root/真实账号/
集群/部署/工作区启停/下载/Coder全构建。

用户截图（已实看）：
`/home/jay1an/.codex/attachments/dd6cb7ed-8b8a-4a4f-ad26-ee2edebbdcd8/codex-clipboard-aa53ffdb-a40e-4181-9218-9e525827df39.png`。
SignedOutPage用.standalone-card，styles.css仍#fff，继承浅字；上轮只修资源/连接卡遗漏。
请同时检查所有standalone状态（未登录/退出成功/失败/未知）共享卡，使用主题变量修正正文/
次要文字/按钮/焦点；不得改OIDC回调、Cookie、state校验、退出成功判定，不为截图关闭校验。

真实CPU池JSON：id=cpu、open=true、requires_approval_for=[]、gpu_model=none、
gpu_count_total/allocated=0、max_lease_seconds=0。
PoolCard当前无条件显示GPU型号/张数并把时限格式化成0秒。
- CPU池仅呈现CPU/内存相关能力、开放状态与申请方式，隐藏GPU型号/卡数；不臆造CPU/RAM
  汇总库存，不改准入或实际资源权限。GPU池保留相应信息。
- 未声明/非正数时限不显示“0秒”，按既有接口语义隐藏或明确未设置；不能擅自称无限。
  有合法正数继续显示真实时长；不为文案改服务器限额。

中央已备两个定向入口：
```bash
node scripts/review/r26-regressions/standalone-theme-check.cjs <源码根>
python3 scripts/review/r26-regressions/run-portal.py --source <源码根>
```
可先复制中央QA到你的树外运行；前者正文对比度≥4.5，后者CPU无GPU/0秒。
补退出页多状态、CPU/GPU池正负例及相关原回归，正式构建；只需真实候选退出页/CPU池桌面
与窄屏截图，给真实绝对路径并标fixture，勿仅交首页或冒充生产。
交 `docs/reports/W4-R26.md`，可与W1/W3同时开始，完全不等镜像/网络。
本轮不加PodIP读取接口、不依赖W2改DTO；不做SHA/旧矩阵，不新worker。
