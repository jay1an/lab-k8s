# 仅原 W3 R30J：修安装包实际启动与失败保留

沿用原树/分支，从19b18bc/9d308af继续。读中央docs/reports/COORDINATOR-R30H-REVIEW.md。
原三个自执行测试已过，R30G功能/两镜像已验收，不重做W1/W2/W4、镜像、旧矩阵或SHA审计。
你的操作包尚未合流或安装。

修 deploy/coder-candidate/storage-r30 下这六个实际问题：

1. `current` 位于 /opt/lab-storage-observer，但链接目标仅为ref，落到同层不存在目录；应真实
   解析到 releases/<ref>。不能仅测试链接字符串/marker，必须验证current下入口实际可读取。
2. DynamicUser unit直接--registry传/etc私有文件，0600且目录0750，实际无权读。登记文件也经
   LoadCredential或等效的最小访问方式传入，不给它root组/管理员kubeconfig，不放宽token权限。
3. 实际中央observer-source有0700模块目录，copytree保留后非root无法import。只对独立安装的
   公共代码设置适当的目录/文件读执行权限；私有配置仍私有，不能递归修改旧executor或/data。
   检查包外cwd、自包含导入和DynamicUser读取路径，不能只用默认用户跑--help便说低权限可用。
4. 配置冲突校验发生在current切换之后，新ref+冲突配置会改变运行版本。先把所有必需源文件、
   私有配置冲突、目标路径和unit检查完，再安装/切换；失败保原current、配置与旧服务。
   私有文件/units的写入顺序和失败保留应明确，不在拒绝时留下已切换的半装状态。
5. 仅检查observe_once.py不足，缺依赖模块时plan仍通过。检查本次自包含七文件及可导入布局，
   缺少任何必需源文件都在切换/修改前拒绝；不是全包SHA审计，不扫描私有数据。
6. 两unit补合适的[Install]/WantedBy，能真正开机启动；StartLimitIntervalSec移[Unit]。
   保留--no-block、60秒周期及API尚旧时可恢复，不启动任何workspace。

中央复现（自有临时目录，无sudo/systemctl）：

```bash
python3 /home/jay1an/coder/development/scripts/review/r30h-installer-probes.py \
  --source <你的W3工作树> \
  --payload /home/jay1an/coder/development/target/prepare-storage-r30
```

6项须通过，原三脚本也须逐一python运行，不能用unittest discover的0 tests冒充。
测试使用实际七文件payload的副本，保留真实文件权限情形；不要靠把fixture全改成公开权限、
让DynamicUser变root或先手工修symlink绕过问题。若受信凭据输入需要扩展fixture，说明必要性。

另保两服务发布包装器/可信targets现有边界。可将两镜像导入与安装组合成明确一次终端入口，
但不要执行它；真实SA/kubeconfig/token/targets与DB备份由统筹填入。
只交小提交、实际检查及docs/reports/W3-R30J.md；Git跟踪提交相关文件，不提交target/凭据。
不sudo/集群写/真实账号、Secret或个人文件，不新worker/自动消息/下载。
