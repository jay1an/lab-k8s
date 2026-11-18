# 原W3：CPU Jupyter/新工具接入与GPU实际消费者

继续原worktree/分支。eb561a9已合中央，产品624e1cc；统筹实际更新模板 e40be3c5-4e4b-4f52-982e-3b98cd16647d，并用两个受管Namespace中的补充NetworkPolicy精确放行10.0.0.179/32:443，Agent已ready、官方SSH/网页终端/VSCode Web实跑通过。现有Runtime仍bb8c54c…，源码日志修复/主NetworkPolicy第4规则尚未滚动；补充策略与旧controller互不覆盖，后续滚动新Runtime后由统筹验证再移除。

当前成员验收workspace `cpu-agent-r15n` 正运行，禁止worker现场停止/读取。CPU连接问题关闭，不重写已过方案或要求再导旧Runtime镜像。

## 可立即做，不等GPU

1. 准备CPU-only Jupyter候选profile/模板交接，复用两节点已缓存的 `lab.local/workspace-jupyterlab@sha256:78d108b3bb9449548985778535e7038741af97953f24d8cb0e9c60fe9482d092`，不重新下载。
2. 不能原样发布现有profiles/jupyterlab.tfvars：它会启用GPU。CPU候选必须gpu_count选项仅0、gpu_model=none、available_gpu_count=0、无GPU RuntimeClass/taint，保留同一用户Home、NSS、可信workspace ID、CA及正常gate。
3. 用户Mac目前只配置两个候选主域名，尚未配置动态应用通配DNS。优先研究并用实际本机Jupyter+官方Coder代理验证同源路径访问（链接/base_url/重定向/静态资源/kernel WebSocket一致且owner-only）；不要只把subdomain=false就宣称可用，也不让用户先部署一套额外DNS。确实无法同源时交清楚最小入口方案及未测项，由统筹决策，不改网关或TLS。
4. W1会先交cpu-dev r15k新工具镜像ref/路径。拿到样例即可做固定镜像profile与新旧版本并存交接，不等CUDA完工；新镜像未导入前不发布可启动状态，不影响当前旧CPU工作区。旧image_catalog能力不同的镜像不能盲目共用全局startup标志；避免选了Jupyter镜像却启动不存在的code-server。
5. 新profile/代理方案各自小提交；有实际消费者级目标测试，正常URL/前缀与非owner拒绝，模板官方导入保持。你不发布现场、不读private，本机合成即可；真实浏览器由统筹验收。

## GPU可以准备，接线等W2小契约

W2 d830202的admit.gpu已有样例 `contracts/r15-gpu-admit.example.json`；但最终Runtime Decision仍未交完整约束。与W2并行整理helper→Terraform→PodSpec→最终准入的消费，等待R15P内部Decision schema+样例，不等库存全部测试。

把逻辑type_id与真实硬件label分开；external helper输出只能字符串，需真实解析并传递可信selector/显存/整卡数，不让用户自填selector冒充。最终准入核对实际PodSpec、requested GPU资源和绑定type，缺/错/冲突约束/混卡未知拒绝；CPU保持兼容。首轮真实仅同型T4，CUDA应用测试后续现场。

交 `docs/reports/W3-R15P.md`，Jupyter/工具/GPU分别列状态，可以先交CPU。原绑定/Home/准入owner/公开origin不改。无root/kubectl/真实账号/DB/Secret/个人Home/导入/网关写，不新worker或自动消息。模板里的网关变量若改IP，Runtime策略也必须同步；不能声称只改模板IP就足够。
