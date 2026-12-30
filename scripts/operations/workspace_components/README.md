# 刷新工作区预装组件

门户在浏览器内读取[预装清单](../../../web/lab-portal/src/lib/workspace_components.json)。只收录官方镜像激活后的系统、工具和 Python 包版本。不读学生工作区、个人镜像或训练脚本，不执行第三方包安装。

在仓库根目录离线校验当前清单。

```bash
python3 -IB scripts/operations/workspace_components/catalog.py
```

[模板配置](../../../deploy/workspace-templates/profiles.json)、镜像摘要或[发布版本](../r71/versions.py)更新后，先核对已发布的工作区目录和计算节点缓存。在控制机使用已有运维上下文重新采集。每次运行覆盖本地清单，提交前检查差异。

```bash
python3 -IBu scripts/operations/workspace_components/catalog.py --refresh-from lab-t4-01
git diff -- web/lab-portal/src/lib/workspace_components.json
```

脚本在隔离的临时命名空间启动只读容器，要求使用节点已有镜像，核对实际摘要后用[工作区初始化逻辑](../../../deploy/workspace-images/student-env/student_env.py)激活环境。只用临时内存目录，无 GPU 申请，无学生盘。全部通过并移除临时命名空间才写入清单。另一台节点可单独采集后比对，不能把静态软件版本当作对显卡、驱动或真实训练的验证。

门户只在模板版本、环境、资源池和工具一致时显示清单，有版本记录的镜像摘要也必须相符。不匹配时保留原有目录操作，省略组件详情。个人镜像需要独立验证。正式切换前在预览中用专用验收账号运行 [components 检查](../../review/r59/components.cjs)，该检查只到创建表单，不提交工作区。
