# R57 第八轮验收及单账号上传

中央 11701b2c 加 W1 97ad4872..5f73cd98，包含第七轮保留的链接修复和第八轮根目录修复。与验收树逐文件一致后合入 73103019。未推送，未改 main。

- runtime 8 项，ingest 20 项。linux_layers.py 分别运行 runtime、ingest、joint，根目录及带点前缀的合法文件通过，非法根文件、根链接及越界反例继续拒绝。joint --official 在未修改归档或过滤成员的情况下通过全部 20 层。
- 临时组合和合流后全新导出的代码均通过 joint05.py 十例，含两节点、冷缓存和错误摘要。PostgreSQL 16 下合流后 Go 顶层 251 项通过。该组节点命令与 Coder 为替身。
- 真实账号阶段使用 01 上仅回环可达的独立 Policy、W3 和私有 Unix socket PG。入口只允许本次 r44qaabf396 会话，实际向 Coder 验证 UUID。随机无关会话被拒。未更改线上数据库、入口、模板或既有工作区。试点状态保存在 target/r57-live/cpu01，命令退出后监听与数据库停止。此为受控 API 试点，尚未开放门户自助。
- CPU 官方归档 1745814528 字节，经 209 个分块提交，W3 试点展开预算 8 GiB、单层 4 GiB、30 万条目。标准化 manifest e4a037fe97b11d0f906be1b70d5784ad92ae4d590dbca21ad1f05f931ba36bf5。重启后 --check 核对私有记录、唯一 pending 探测任务、读令牌下载及文件 SHA-256。镜像状态 checking，尚未批准。
- 运行依赖中央 target/r57-live 下本机离线 Go 编译的 lab-policy、lab-policy-personal-job，以及同机既有 R26 CPU 归档、PG16 工具和 QA 登录资料。试点仅限上述固定归档，不处理学生自带镜像。没有启动任何真实工作区。

## 下一步

01 终端执行 sudo -v && /usr/bin/python3 -IBu scripts/operations/r57/pilot.py --probe。宿主 sudo 无缓存，需要用户终端验证。仅 ctr 子命令使用 sudo，随机独立命名空间，固定 CPU 镜像，非 root 只读运行。准备入口禁用，成功应为 pending。后续仍需管理员审核、两节点正式准备、实际工作区启停和撤权。若失败保留输出检查，不直接改库。
