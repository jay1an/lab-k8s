# R55 上线预检

中央 d80972dd。生产环境保持 R54，未切换 Policy 或门户。此前目录 GET 返回 404。

- 线上 Policy 只读身份读取两套活动模板、模板版本、公开参数及变量均为 200。两份 CPU 和一份 T4 摘要与 R53/R54 一致。CPU 默认 cpu-dev-diagnostics-r26 启用 Jupyter，另一个 cpu-vscode-web-v4-145-2 关闭 Jupyter。gpu-t4-pytorch-r33 启用 Jupyter。
- 隔离 PG16 用 scripts/review/r55/registration_test.go 复现管理员 HTTP。新建环境 201，版本登记 400 invalid creation pool。validateCreationOptions 的池检查提前拒绝 CPU。线上的缓存镜像发布要求有创建映射，省略选项也无法发布。先交 W2 修复。不能靠直接写库或假装 GPU 来登记。此前组合只验证了已有记录的读取，遗漏写入路径。
- 门户生产构建及产物检查通过。python3 -IBu scripts/review/r55/browser.py --preview --trial 在 Chromium 的 R44 会话临时替换门户静态资源与示例目录（使用现场版本 ID），其余访问真实服务。两项 CPU 链接在官方表单的选中值正确，实际选第二项，按账号限额设 1 核 2 GiB，创建临时 r55-vscode-check，确认构建参数和 Pod 镜像摘要 8b4e536d 开头，Agent 已连接。已停止、删除试验工作区并核对额度释放。未触碰学生工作区。仅为预演。
- 待修复后重跑登记、生成器和读取测试。构建 Policy 离线镜像并导入 02，维护正式离线摘要允许列表（目前仅 T4），经管理员接口发布三项并核对现网，随后切换门户并在不传 --preview 的情况下重验。02 当前批处理 SSH 未认证，若仍需交互式导入由用户执行专用命令。
