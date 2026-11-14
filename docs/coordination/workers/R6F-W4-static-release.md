# 给W4：修复真实静态发布路径与产物溯源

你继续W4，基线`coordination-round6-review-v1`。先读ROUND6-FIXES、COORDINATOR-R6与AGENTS；
原干净工作树新分支`worker/w4-round6-fixes`。只改web/lab-portal、deploy/lab-portal-candidate和
报告W4-R6F，不开新worker。中文和正式fixture隔离的改动本身已通过，保持这些成果。

本次阻塞不是截图问题：统筹用普通用户提取nginx实际运行同一配置与Docker COPY布局，
healthz200，/lab/、/lab/resources、JS资源全部404。Node serve-dist截图不覆盖这一错误。

请完成：

1. 修正Docker COPY/发布目录与nginx root/alias，使`/lab/`、深链接刷新、JS/CSS/map有效，
   非门户根/未知静态资源仍正确404，健康检查、缓存、SPA回退合适。实际非root回环nginx验证
   与发布同一布局，不能只用Node仿造。统筹提取的可用二进制位于
   `/home/jay1an/coder/development/target/review-round6/nginx/root/usr/sbin/nginx`，没有系统安装，
   可复制到自己忽略目录使用；只绑定高位回环端口和自己临时日志，不能操作系统服务。
2. package-release不能把旧dist贴上当前source_ref/另一个hostname。构建时写不可变metadata，
   包括源码ref、公开origin/wildcard/环境/fixture关闭、锁文件/配置/产物hash；打包必须与实际
   构建metadata一致。不匹配、脏产品/部署输入、缺metadata、REPLACE/非法URL/错误环境均拒绝。
   Docker构建缺必填公开参数也应早失败。不可随打包时env伪造已编译值，不重用旧发布产物。
3. 更新同源路由输入：官方Coder内部3000；Policy公共`lab-policy-public.lab-policy.svc:8099`，
   内部`lab-policy-internal:8100`不对外；保持最长前缀与WebSocket/应用代理归官方Coder。
   origin和无scheme wildcard按共同参数。不再写不存在的lab-policy Service或把公共API送内部端口。
4. NetworkPolicy不能默认相信不存在的ingress-nginx。使用显式网关来源输入并拒绝未决部署，
   当前host Caddy配置需联合验收才能核对，不自行读提权配置/放开全部来源。补最小离线候选渲染/
   校验入口，缺镜像digest/网关来源等不能生成“可部署”状态；初始示例只作review。
5. 保持生产默认不带fixture/假账号/开发token；评审/演示构建显式标记；登录201 Cookie/CSRF
   真正交接仍与W2核对，不能把官方邮箱login当用户名中文登录已完成。用户已明确新设/重置支持5位，W2正在补做身份方案评估；
   本轮不自己引入密码制度/收集密码或伪造会话。真实连接按钮保持官方handoff和独立健康状态。

运行npm check、正式构建扫描、实际nginx端点/深链接/资产、打包正负例与metadata一致性。
可以参考统筹`scripts/review/r6-candidate-probes.py --section portal --nginx <路径>`，不可屏蔽用例。
提交后再构建精确ref的静态包，实际文件hash/source_ref写入报告`docs/reports/W4-R6F.md`；
镜像未构建仍明确待构建。4190及其他服务不停止/替换；不apply/server dry-run、不改网关DNS/TLS、
不使用宿主socket、不触碰旧门户或真实凭据。无需root即可完成以上修订。
