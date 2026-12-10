# W4 GPU 恢复：逐卡未确认与旧模板缺采样提示

日期：2026-12-10。工作树 `w4-round6-joint`；源码 **`8bb87bb`**。

## 1. 逐卡分配

- 节点有 GPU 时，逐卡 `allocation=unknown` 单独显示 **“未确认”**；
- 型号/单卡显存/利用率仍按现有 fresh 规则显示，不再因分配未知隐藏；
- 部分卡未知时其余卡照常显示“已分配/未分配”；
- 汇总“已分配”仍来自集群账本；
- 说明改为“逐卡分配采样独立于节点清单与显卡遥测；未确认不等于未分配”，
  不猜测宿主机故障；
- 工作区名称可见性、无 GPU 节点、颜色规则未改。

## 2. 工作区旧模板/采样

- `template_outdated && runtime unavailable`：就地提示
  “旧模板且暂无实时采样”，说明可信规格仍显示，保存进度后自行在 Coder 择时更新，
  附现有 Coder 安全入口；
- 最新模板但无 `workspace_runtime_v1`：显示“暂无实时用量采样”，不写 0；
- 停止、过期、获取失败、配置未知分支保留；
- 运行用量区分实时/历史/刷新失败文案保持。

## 3. 验证

- 新增逐卡两卡未知/单卡恢复/全恢复测试，以及旧模板/最新模板缺采样区分测试；
- 全部 **146 passed / 17 skipped**；类型 0；`npm run check` 生产构建通过。
- 逐卡组件测试覆盖：两卡均 unknown、单卡 unknown 其余 allocated、全部恢复；
  W5 继续用现场脱敏样本核对 unknown→unallocated→allocated 变化。
- 生产构建配置沿用 `https://coder.lab.apple1ab.site`、
  `*.apps.lab.apple1ab.site`、`https://idp.lab.apple1ab.site/realms/lab-candidate`。
- 未部署、未操作宿主机/旧工作区；隧道已断开，未重拍浏览器截图。
