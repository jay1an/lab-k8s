# Coder 工作区模板

CPU 与 T4 从同一份源码生成。以下命令在仓库根目录运行，使用[运维验收环境](../../scripts/review/README.md)。日常修改和复核无需试点账号、旧版归档、Git 历史或集群凭据。

## 在开发机复现

```bash
python3 -IB scripts/operations/workspace_templates.py check
python3 -IB scripts/operations/workspace_templates.py build --output target/workspace-release
```

`check` 在内存中生成两个包并检查文件清单和 [SHA-256](release.json)。`build` 另写出两份 tar，目录必须不存在。每份只含一个 `main.tf` 和 Terraform 实际读取的七个脚本。打包时统一排序、属主、时间和权限。命令不会上传、切换模板或重建工作区。

现网 R79 的 tar 还包含旧测试、说明和试点样例。新包的整体摘要与旧包不同。已用[历史构建入口](../../scripts/operations/r79/account_templates.py)复核[原包摘要](../../scripts/operations/r71/versions.py)及两套模板各八个运行文件的字节。以后改动以这里的源码和运行文件为准。

## 修改与复核

[生成器](../../scripts/operations/workspace_templates.py)按下列顺序用 Jinja2 严格模式渲染，保留末尾换行，各段间再加一个换行。CPU 与 GPU 的差异在相应段内标明。

| 需要改的行为 | 源码 |
| --- | --- |
| 输入、节点、镜像及参数校验 | [inputs](inputs.tf.j2) |
| Coder 创建选项和默认值 | [parameters](parameters.tf.j2) |
| 终端、应用入口、启动脚本 | [agent](agent.tf.j2) 和[工作区内工具](../coder-pilot/workspace/scripts/) |
| 资源准入、镜像限制、挂载授权 | [admission](admission.tf.j2) |
| 容器、卷、节点调度、网络 | [pod](pod.tf.j2) |
| Python 环境和训练客户端 | [student-env](../workspace-images/student-env/) |

仅将[包源的公开证书](../platform/python-index/issuer.crt)嵌入模板，生成前核对[既有指纹](../../scripts/operations/training_scope.py)。更换 GPU 镜像时一起核对准入条件、镜像登记、节点缓存及 [硬件清单](../../services/training-hardware/fleet.json)。

```bash
python3 -IB scripts/operations/workspace_templates.py preview --output target/workspace-review
for name in lab-cpu-small lab-gpu-t4; do
  dir="target/workspace-review/$name"
  cp deploy/workspace-templates/.terraform.lock.hcl "$dir/"
  terraform -chdir="$dir" fmt -check
  terraform -chdir="$dir" init -backend=false -input=false -lockfile=readonly -get=false
  terraform -chdir="$dir" validate
done
```

`preview` 只输出待评审的文件和摘要，允许本地未确认的修改。离线时先给 Terraform 配置包含[锁定版本](.terraform.lock.hcl)的本地镜像。比较两种输出，检查格式和验证结果，复核后再更新 `release.json`，运行 `check` 和 `python3 -IB scripts/review/check.py --only ops`。发布时先创建未启用的版本，记录原版本和回退条件，用独立验收账号验证后单独切换。已有工作区保留当前构建。

## 在 01 只读核对现网

```bash
python3 -IB scripts/operations/workspace_templates.py verify
```

[核对逻辑](../../scripts/operations/workspace_release.py)从 Coder 只读事务取得两个活动版本、原包摘要和允许公开的参数，与[部署参数](profiles.json)及 Policy 公共卷授权核对。日常巡检也会检查。异常时先定位版本、参数或授权差异，保留线上状态，避免直接重跑历史切换脚本。

- 参数文件不包含成员名单。`public_volume_claims` 由部署端按账号私下提供，Coder 与 Policy 两侧一致才通过。旧开关 `enable_public_volumes` 无法单独反映实际挂载范围。检查只展示匹配人数，账号标识、凭证和真实变量文件都不入库。
- 工作区内 `coder_public_gateway_ip` 仍指向 01 的兼容入口，浏览器入口在 02。调整前需验证工作区内登录、应用、回连和回退路径，不能按浏览器地址直接替换。
