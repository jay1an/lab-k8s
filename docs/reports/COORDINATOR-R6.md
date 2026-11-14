# R6 统筹验收：代码已合成，候选发布不通过

后续需求确认：用户已明确新设和重置继续支持5位，要求先评估其他方案。W2追加
`R6F-W2-five-character-auth-evaluation.md`，优先验证独立IdP+官方OIDC；尚未采用/部署。
下文兼容实测和“当时待选择”保留为历史记录，以 [当前评估](../coordination/AUTH-FIVE-CHAR-OPTIONS.md) 为准。

验收日期：2026-11-14。分支 `integration/review-round6`；四方原始提交合成至
`fad5352`，随后添加本报告、验收脚本和修订任务。定位标签
`coordination-round6-review-v1` **仅为待修订基线，不是验收通过或部署授权**。
R5 通过版本 `coordination-round5-integrated-v1` 保留，main 未改。

## 读取与合成

| Worker | 原始提交 | 集成提交 |
| --- | --- | --- |
| W1 | e139be7、3712e2f | 4a3799e、6d9b720 |
| W2 | 6bf1da8 | f92753a |
| W3 | 10277a0 | 8f819a5 |
| W4 | 6411b9b、561d2f3、19b165d | 2ee4407、609f4c5、fad5352 |

读取了四份 `docs/reports/W<n>-R6.md` 和相关代码、清单、运行包、配置及操作说明。
统筹只合成、审查、编写验收程序和指导，没有代写产品修复。

## 已执行且通过

- Portal `npm run check`：契约、类型、构建、45 项测试通过；17 项 live 默认跳过。
- 真正 Resources → Policy → 实际 Portal LiveApi，再单独执行被跳过的 live 测试：
  v1.1 九项、v1.2 健康八项及部分故障八项，25 次执行全部通过；最上游 Kube/Coder 为本机模拟。
- Policy 全部 Go 测试（真实隔离 PG16）、helper 测试及 vet 通过。
- Runtime Go 测试及 vet 通过；Storage 执行器37项、宿主存储工具55项通过。
- Terraform fmt；在新测试目录从现有两份镜像目录离线 init 后 validate 通过；
  五个 mock plan 及 gate wiring 通过。直接在源码目录 validate 曾因尚未安装 provider 失败，
  补齐隔离目录依赖后通过；没有进行集群计划或应用。
- 官方二进制兼容脚本在随机库重跑，用户名直接登录400、无邮箱建号400、新建/重置5位密码400、
  合法密码重置204、合成旧5位密码哈希登录201、Cookie读取200、失效及停用会话401均与报告一致。

以上不能证明候选镜像、真实集群存储、网页终端/IDE/SSH已通过。

## 候选检查：25项中2项通过、23项失败

程序 `scripts/review/r6-candidate-probes.py`；结果在忽略目录
`target/review-round6/probes-{pack,config,coder,portal}.json`。
这25项是发布检查场景，失败数不是独立缺陷数量。

### W1：运行包还不能供 W3 使用

1. `--candidate --coder /bin/true` 返回0：只查前4MiB的 `+lab.` 不是官方产物验证。
2. 包内只有 coder/terraform，没有 `lab-policy-helper`。
3. terraformrc 镜像路径 `/opt/terraform-providers` 与 W3 挂载 `/opt/lab/runtime/providers` 不同。
4. provider 改0644或替换 terraformrc 后，`--verify` 仍成功；关键配置未入哈希且未验执行位。
5. Dockerfile 在 `/usr/local/share/lab-runtime` 校验 `bin/coder`，却 COPY 到
   `/usr/local/bin/coder`，校验路径不存在。未实际构建镜像，不声称构建成功。
6. 运行包 README 仍推荐定制版本。Coder 恢复核验仍只有行数，不能满足不可变ID/关联要求。

### W2：严格校验、启动配置及恢复核验不完整

1. 只改 example 的两个环境开关就能渲染原111/222/333示例UUID，不能声称拒绝假ID。
2. 拒绝 W3/W4 一致的候选输入：强制公开origin写`:443`，又拒绝嵌套应用子域。
   浏览器默认443的Origin通常省略端口，现有Policy按字符串匹配，不能只让样例自测通过。
3. 渲染缺 `LAB_POLICY_CODER_TOKEN`、bootstrap admin、Coder service/port、监听地址等，
   地址还写成不存在的service及8080；`secret://`不是现有程序支持的凭据解析方式。
4. 合法显示名 `Lab's CPU` 生成的 seed SQL 实际执行报语法错误。
5. 在随机隔离PG中分别改变 platform_admins、budgets、binding.template_id、
   ledger.reserved_gpu_standard，恢复比较全部漏检。
6. 原 `--self-test` 会先DROP固定名 `r6src_pl/r6dst_pl`，不是报告所称随机库；
   统筹没有运行这条不安全入口，自己的复现仅用新随机库并在结束清理。
7. DSN处理需保留认证/TLS语义；真实Coder库的身份/构建核验由W1补，不能用Policy自测代替。

### W3：官方 Coder 会在启动前拒绝当前配置

1. 实际官方二进制报：
   `hostname pattern must not contain a scheme: "https://*.apps.coder-candidate.lab.internal"`。
   wildcard必须是hostname，不能带https方案。
2. renderer接受 `@sha256:xyz`，不能称为严格digest校验；输入文件被当shell source执行。
3. 新Coder仅有 `app.kubernetes.io/name=coder`，Runtime生成的工作区网络规则选择 `app=coder`，不匹配。
4. 没有交付明确完整的helper URL/令牌 Secret键契约；Policy默认仍向Runtime投影8080，候选实际3000。
5. 回滚建议 `kubectl delete -f candidate.yaml` 包含Namespace，会级联删除运行包PVC等资源；
   “先记录”不能保全数据，应移除这条命令并交明确保留清单。
6. 候选发布入口仍未接线；不得把只有6对象的渲染当完整平台已准备好。

### W4：健康检查通过，所有门户路径实际404

在用户目录提取Ubuntu nginx包，普通用户回环启动；未安装系统包、未操作systemd。
原配置仅替换监听地址、临时日志/MIME路径及等价的测试root，保持Dockerfile文件布局。

- `/healthz` 200，但 `/lab/`、`/lab/resources`、实际JS静态资源全404。
- 原因：Docker COPY dist 到HTML根，而nginx查找HTML根下的lab子目录。
- 已构建JS与打包时声明的公开hostname不同仍生成成功；`REPLACE_ME`也被接受。
- 路由表把Policy公共流量送到内部8100及不存在的`lab-policy` Service，实际应为
  `lab-policy-public:8099`；Coder实际3000。NetworkPolicy写死不存在的ingress-nginx。
- 正式构建默认去除fixture、中文环境文案修改本身通过；本机Node静态服务截图不能代替nginx发布验证。

## 官方鉴权结论需要补正

固定官方二进制：`Coder v2.38.7+2a7bf82`，源码提交
`2a7bf826071c845d07079fad601c08a7b942efb0`，文件SHA-256
`5f21f1f135757dc2e9fce89cc210819fe04db395ad00dcbd60b7fcaf05891859`。

统筹新增 `scripts/review/r6-official-token-probe.py`，在官方回环服务和随机PG实测：

| 普通账号 token 请求 | 实测 |
| --- | --- |
| `scope=read_only` | 400，未知scope |
| `scope=workspace:read` | 201；工作区列表200，users/me 404，建号404 |
| `scope=user:read` | 201；users/me 200，列表200但可能过滤为空，建号404 |
| `scopes=[workspace:read,template:read,user:read]` | **201**；users/me、列表200，建号404 |
| `scope=all` 正对照 | 201；建号201 |

Premium service_account被拒绝，不等于普通账号不能生成受限token；**暂不要求购买或给Policy全权限token**。
上述是有限验证，空工作区列表不证明跨账号workspace/build/parameters真实读取成功；W2须补有数据的
正负用例、精确所需scope、专用账号生命周期及凭据保全方案。不会把真实owner token写入配置。
登录返回201，原worker脚本按200提取session的分支也应更正；矩阵必须有断言，不能全部返回0。

旧密码实测是向**合成账号**写兼容哈希，未读取/修改现网密码；真实迁移仍待备份恢复。
5位新设/重置制度与官方规则冲突，已向用户发起选择，未替用户改变制度。
用户名/免真实邮箱可考虑独立小适配层+保留域内部标识，但账号UUID不重建，历史空邮箱、改名、
Cookie登录回跳需完成闭环；不能把只跳转官方邮箱登录页算用户名登录已完成。

## 新的只读现场线索

`/etc/systemd/system/lab-portal-gateway.service` 可普通用户读取，User为
`lab-portal-gateway`，ExecStart是 `/etc/lab-portal/caddy run --config /etc/lab-portal/caddy.json`。
这说明存在host Caddy网关；配置目录无普通用户读取权限，**尚不能证明它持有哪条443路由**。
没有读取私钥/Secret，未重启服务；准确路由和TLS输入留联合验收。

## 后续

继续原W1–W4，不开新worker。按 `docs/coordination/workers/ROUND6-FIXES.md` 和
各 `R6F-W<n>-*.md` 修订。先关闭上面的普通用户可复现问题，再准备候选现场联合验收。
现网、旧emptyDir、Home/PVC、4190评审和另一套lab-portal均保留；未执行root、集群写、
server dry-run、镜像导入、真实DB恢复、DNS/TLS/网关变更或切流。
