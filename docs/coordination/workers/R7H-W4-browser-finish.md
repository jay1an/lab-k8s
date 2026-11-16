# 原W4：代理已通过，仅修handoff作用域并完成真实浏览器

本收尾已交付并通过统筹原9/9、独立12/12及真实浏览器复跑，正式关闭。当前进入[用户页面联合验收](../PORTAL-REVIEW-R7.md)，不重复执行下文任务。

继续原`worker/w4-round6-joint`，当前代码`64e9ed5`、报告`b270ecc`，不新worker/分支。
中央最新复验已接受代理和退役：原16项、12项正常路由、10项raw/upgrade/退役以及独立5项
均通过。不要返工代理、改hand off字段或重复历史全套。统筹只指导/合成/验收。

## 1. 修浏览器程序真实运行错误

`identity-browser-check.cjs`的`handoff`只在main内定义，而顶层login函数直接读
`handoff.idp_issuer`，运行到IdP页就ReferenceError。统筹用实际login函数配最小假Page做
运行时预检已复现，未填写真实凭据；该预检不是浏览器验收。

将本次已经严格校验的handoff对象显式传到login（member/admin两条调用都覆盖），不从
任意URL/页面取配置、不引入全局可替换的目标。复用handoff完整校验，保留权限/有效期/
完整origin/realm/填密前页面校验；不要删除中文检查或绕过登录来消除错误。
中央`scripts/review/r7-browser-login-preflight.cjs`可作快速运行前检查，不能替代真实浏览器。

## 2. 等W2修订交接，再实际跑原清单

原W2的OIDC与回收已通过，但其自检临时server还占公开端口，且本次realm尚未启用中文；
已单独给W2收尾。等其包含新源码的活handoff，按public_origin绑定预览，不能再用旧run。
你可以先修作用域，不需要等后端。后端就绪后：

- 两独立context真实登录member/admin，Coder/Lab响应都200、UUID正确；刷新和隔离成立。
- **读取实际Lab is_admin**校验两人角色，不能只检查fixture.lab_admin；成员访问已有管理
  API应403、管理员同读API成功，并核对中文菜单，沿用冻结路由。
- 缺失/错误CSRF均拒绝；正确值完成PENDING申请及CANCELLED取消，检查实际响应状态字段，
  不用“不是PENDING或字段不存在”当取消成功。
- 深链接正常回跳；外部及协议相对redirect不离开允许路径，internal不可达，故障不回fixture。
- 实际IdP页面中文，密码仅填本次精确origin/realm；凭据、code/state/CSRF不入日志截图。

截图/结果写忽略target的OUT目录（不存在就创建），默认也不写回Git截图目录；提供匿名
入口、中文登录交接和登录后的实际页面，清楚标出资源/存储/连接仍未接。不要用mock或
只跑HTTP脚本当真实浏览器。环境缺浏览器就精确报告，不安装系统包或申请root。

更新W4-R7报告，当前结论在前，旧阻塞/旧run明确标历史；给准确前后端commit、candidate_id、
handoff绝对路径、实际断言/截图/未执行和停止方法。可保留网页供用户与统筹联合看。
本次只做作用域必要检查和真实浏览器，不重跑已过代理边界/全61项或后端矩阵。
root/4190/现网/已有Keycloak/真实账号库/网关等边界保持；worker不自动发消息其他任务。
