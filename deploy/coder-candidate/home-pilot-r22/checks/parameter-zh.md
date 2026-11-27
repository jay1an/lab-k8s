# R24 parameter copy handoff (W3 -> W4, read-only reference)

Internal parameter `name` and API values are unchanged; only user-facing copy changes.
No Scratch parameter exists in the new template.

| internal name | display_name | user description |
| --- | --- | --- |
| `cpu` | CPU（vCPU） | 填写所需 CPU，例如 0.75、6 或 500m；个人盘自动挂载到 `/home/<用户名>`，容量由管理员在门户配置，不再申领 Home/Scratch |
| `memory` | 内存（GiB） | 填写所需内存（GiB），例如 2.5 或 16；个人盘容量不在这里申领 |
| `environment` | 环境版本 | 选择已批准的环境版本；镜像和命名空间不能手工输入；option 显示“环境 <API value>”，value 原样 |
| `host` | 计算节点 | 选择计算节点或自动选择；可在集群页面查看当前分配；option “自动选择”/节点名原样 |
| `gpu_count` | GPU 数量 | 按型号/数量选择整卡；授权在准入阶段完成；option “不使用 GPU”/“N × 型号原样” |
| `scratch_gib` | **removed** | 新版本不显示、不创建 `/scratch` PVC；内部固定 0 |

Validation regex/units/mutable semantics unchanged; validation error strings are Chinese. Old
workspace history with `scratch_gib=0` remains update-compatible; a non-zero old build stays
fail-closed under the old template/guard and is not silently enabled by the new version.

The personal disk usage metadata remains `personal_disk_usage_v1`; the mount is
`/home/<short name>` and capacity is managed in the portal, not a user parameter.
