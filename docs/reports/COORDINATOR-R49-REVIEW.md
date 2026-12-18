# R49 第一轮验收 · 2026-12-18

中央基线 059ec8c0，四个工作树的已提交变更在临时目录组合。W4 93467d3d、1ff53761 单独合入，中央 CSS 与测试脚本已和受测副本逐字节比较。未发布。隔离 Nextcloud + Chromium 实测学生、导师，深浅色，390/1100/1366/1536/1920 共 20 组，标签与值左边缘最大偏差 0px，同排值高度起点差 0px。目视桌面深色和移动浅色截图，字段已对齐，附件文件名与大小间距仍偏紧，另行处理。静态测试通过，scripts/review/r46/second.py 输出 31 条 PASS，含撤回、锁定、材料上传、撤权。截图为合成数据，存于中央 target/r49home/shots。

## 存储候选暂缓合入

W1 d0805e29、W2 77cdddcc、W3 36a48908。分别 3、9、11 项 unittest 通过。中央运行 bash scripts/review/r49/combine.sh 读取三棵树的 HEAD 临时归档，初版与重新归档结果相同。10 项中 1 项通过，8 项断言失败，1 项恢复报错。test_handoff 通过了合成身份导出、claim 名、临时文件双向读写、另一用户列表隔离和手动传播撤权后的旧会话拒绝。未连接真实 WebDAV、工作区或 NAS。

| 负责人 | 未通过用例 | 观察 |
|---|---|---|
| W1 | test_claim、test_unverified | PVC 指向被改动、网络状态未验证，仍判可发布 |
| W1 | test_namespace | 共用 coder-exchange 命名空间，用户工作区不能直接引用 |
| W1 | test_manifest_name | 用户文件 backup-manifest.json 与清单撞名，恢复摘要不符 |
| W2 | test_account_disabled、test_uid | 停用后入组重新放行，注册接受 99 |
| W3 | test_partial、test_stop_during_upload | 短分片被当作完整文件，上传中撤权后仍提交 |
| W3 | test_select | 未指定文件时导出全部 |

返工见 docs/coordination/workers/r49-exchange-02。修复后复跑原单测和组合用例。独立导出现场验证仍是后续步骤，现有 NAS 映射问题未解除。个人盘 --fresh 四卷通过。未改线上服务或个人数据。
