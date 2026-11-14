# W4：保留nginx通过项，只补溯源与渲染失败处理

基线`coordination-round6-joint-review-v1`，先读ROUND6-JOINT、COORDINATOR-R6F。
原干净工作树新分支`worker/w4-round6-joint`，仍只改Portal/候选发布目录和自己的报告。
无需新worker。中文、fixture隔离、nginx布局/路由已经通过，保留，不重拍全部截图。

只需聚焦两处实际复现缺陷并回归：

1. `write-build-metadata.mjs`的git status在`web/lab-portal` cwd又传`web/lab-portal`相对path，
   因而查了不存在的嵌套目录。统筹独立临时Git夹具中，真实脏App.tsx被记录dirty=false；
   恢复该源文件后，package-release还可接受这个metadata。修为仓库根/准确路径检查，覆盖
   产品和部署输入，`PORTAL_SOURCE_REF`在存在Git时不能绕过dirty检查。Docker无Git的来源证明
   与输入hash准确记录信任边界，不把任意自报ref当已验证。
2. `validate-candidate.mjs`把kustomize失败统统catch为“工具不可用”，其他正则通过后退出0、
   写空candidate.yaml。缺工具/渲染失败/非法YAML均应失败关闭，不报可部署；review可以允许
   明确未填部署输入，但也不能把语法/渲染失败当成功。最终产物必须非空且含正确对象。

回归需包含：临时Git的脏产品/脏部署输入、设置PORTAL_SOURCE_REF的情况、源码恢复后的旧metadata
拒绝；fake kubectl退出失败、缺kubectl、真实kustomize成功。不要把新逻辑只写进单元fixture。
`scripts/review/r6f-candidate-probes.py --section portal`是统筹实际复现，旧门户6项仍保持通过。

最后在干净精确ref运行npm check/正式build/正向package/真实普通用户nginx；负例用副本，
交付正向包最后重验。Node/nginx路径沿用已有工具，不安装系统包、不使用宿主socket，
镜像未构建仍明确未构建。密码5位路线由W2实测，本轮不自行做登录产品或引入密码转换。
报告`docs/reports/W4-R6J.md`附实际命令/结果/包source_ref/hash；4190不停止、不替换。
