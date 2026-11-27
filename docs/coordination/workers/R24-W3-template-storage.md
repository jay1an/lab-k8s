# 原 W3：移除 Scratch、中文参数、防止 root 子目录再生

沿原工作树/分支，不新worker。以中央已发布产品 `e638609` 对应源码为基线，保护自己未提交文件；
按中央当前相关文件合流，不能用旧整目录覆盖R23 metadata、网关.205、UID/GID或现有安全规则。
只改受控workspace模板、Runtime初始化/相关检查与自己的报告。W4可同时开工，无需等它。
不sudo/SSH/真实API/库/Secret/集群/现有用户文件/镜像导入或下载；不启停a1/a2。

## 已实际查明

- r22a两实例各1CPU/2Gi，旧e443、Agent connected，共用1Gi RWX Longhorn PVC。
- /home/r22a根可写、不是只读挂载；dev却root:root 0755且为空，31011不能写。
  统筹已用r22a自身权限保留空旧目录、创建31011:31011 0700新dev，双实例fsync读写过。
  不要再次修这个现场目录。根目录仍root:root 0777，不能声称已经靠POSIX mode完整隔离。
- HomeInitPodObject把PVC挂在/home，但没有显式workingDir。CPU镜像默认/home/dev的
  CRI目录创建行为是可疑来源；需核对实际镜像配置并以受控本机用例说明，不把推断写成证实。
- 模板仍公开scratch_gib输入，而实际guards仅允许0。Policy params.Spec已兼容缺少该参数，
  缺失按0；显式非0仍拒绝。本轮不需要W2改协议。

## 工作

1. 新模板创建页彻底不显示Scratch参数，内部保持scratch=0，不创建/scratch/PVC。
   去掉公开data coder_parameter或用固定版本真正支持的隐藏方式；不要只在浏览器遮元素。
   保旧workspace历史scratch_gib=0的更新兼容，旧值非0仍失败关闭，不绕Gate/账本。
2. 用户可见CPU、内存、环境版本、计算节点、GPU的display_name/description/validation/option文案中文，
   保留参数内部name、CPU/内存单位与原校验/immutable语义，不翻译镜像ID、路径、型号或API值。
   说明个人盘自动挂到/home/<用户名>，容量在门户由管理员配置，此处不再申领一份Home或Scratch。
3. 查清初始化镜像工作目录与挂载路径的关系。显式安全workingDir，保证辅助Pod不在用户盘
   隐式创建root:root子目录；补生产producer/相关admission测试，不放宽root、hostPath或token权限。
   新目录以注册数值UID/GID创建，保留既有文件；不递归chown、不chmod777、不清PVC或重做Home。
   如根0777收敛确需管理员动作，只交限定该PVC/路径的操作建议和风险，不自行执行/扩本轮架构。
4. 保留personal_disk_usage_v1统计，测试采集路径与实际HOME一致；旧无指标模板仍能运行。

## 验证与交付

定向Terraform fmt/validate与相关mock，真实新tar的字段列表无Scratch、有中文和metadata；
tar必须目录条目先于文件，不带.terraform/tfstate或凭据。交一份真实新源码包，不能复用旧file_id。
提供默认镜像WorkingDir与修订后init显式路径证据；新目录数值身份/既有数据保留用例。
给出原e443与新2a17498c现有workspace安全升级步骤，但不操作它们。
不重跑NAS/旧全矩阵/SHA框架，不重建workspace镜像来解决这个路径问题。
先交参数中文对照小ref给W4，报告 `docs/reports/W3-R24.md`，标明测试执行/跳过及边界。
