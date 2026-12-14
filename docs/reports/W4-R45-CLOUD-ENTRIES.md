# W4 R45：门户和指南网盘入口统一

日期：2026-12-14。工作树 `w4-round6-joint`；源码 **`64c7d31e`**。

## 入口与开关

统一命名：**我的文件 / 公共数据集 / 公共模型 / 论文归档**。

| 入口 | 开关（默认） | 地址 |
| --- | --- | --- |
| 我的文件 | 未设为 disabled 时启用；`VITE_CLOUD_DRIVE_ENABLED=disabled` 关闭 | `https://cloud.lab.apple1ab.site/` |
| 公共数据集 | `VITE_CLOUD_LIBRARY_ENABLED=enabled`，默认关闭 | `/apps/lab_library/datasets` |
| 公共模型 | 同上，默认关闭 | `/apps/lab_library/models` |
| 论文归档 | `VITE_CLOUD_PAPERS_ENABLED=enabled`，默认关闭 | `/apps/lab_papers/` |

- `VITE_CLOUD_DRIVE_URL` 可覆盖根地址，仅接受 HTTPS；
- 新地址均由可信 HTTPS 根生成，固定页面路径，不带 token/用户标识；
- 网盘关闭时隐藏整个“资料与网盘”区及总览网盘 section；
- 公共库/论文未开启时总览显示“尚未开放”，不提供链接；
- 删除本树旧 `publicLibrary` 导航、页面、测试和配置，不引回旧候选。

## 页面与指南

- 总览“资料与网盘”：
  - 我的文件；
  - 公共数据集/公共模型（启用后说明点“上传资料”、后台暂存校验发布、工作区
    `/datasets`、`/models` 只读、同名保留原件）；
  - 论文归档：毕业论文及已发表期刊/会议等小论文，可按篇提交；学生只读自己的，
    教师确认归档；不进入公共库，学生提交不触发最终归档；
  - 与工作区个人盘 `/home/<用户名>` 的区别；
- 导航统一使用四个名称，未开启项只显示状态提示，不渲染死链；
- 指南新增第 6 节，覆盖以上流程与权限边界；删除旧“毕业论文提交入口待后端开放”
  占位文案和旧“公共资料”候选；
- 保留工作区个人盘、官方 Coder 入口和管理员导航。

## 验证

最短复跑：

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint/web/lab-portal
PATH=/home/jay1an/coder/tools/bin:$PATH \
  npm run test -- src/tests/r45-cloud.test.tsx
npm run typecheck
VITE_CODER_ACCESS_URL=https://coder.lab.apple1ab.site \
VITE_CODER_APP_HOSTNAME=*.apps.lab.apple1ab.site \
VITE_IDP_RUNTIME_CONFIG=true \
VITE_IDP_TRUSTED_ISSUER=https://idp.lab.apple1ab.site/realms/lab-candidate \
  npm run build
```

结果：

- `r45-cloud.test.tsx` 5 项通过（默认仅我的文件、库/论文独立开关、三者全开成员/管理员/
  键盘、网盘关闭保留原入口）；
- 全部 **172 passed / 17 skipped**；typecheck 0；
- 生产构建（默认开关）通过：`index-Ch09vyG-.js`（399.83 kB）、`index-CbXY928s.css`；
- 生产构建（库+论文开启）通过：`index-BNL_Upqg.js`（399.83 kB）、同 CSS；
- 构建元数据 `ref=64c7d31ebaa0`，`dirty=true` 仅因保留旧 QA 未跟踪测试；
- 浏览器（Chromium 133.0.6943.0，合成 fixture，库/论文开关开启）：
  - 成员四入口精确 href + 键盘 focus PASS；
  - 管理员入口 + 审批导航 PASS；
  - 390px 移动端四入口与个人磁盘可见 PASS；
  - 390px 指南 PASS。

## 未联调与边界

- W4 未登录真实 Nextcloud，未验证 `/apps/lab_library/*` 与 `/apps/lab_papers/` 的
  实际页面/权限；W1/W2 完成后由统筹逐项验收再按开关启用。
- 公共库上传、自动发布、同名保留、论文提交/教师确认均未在本轮真实联调；
  门户只按约定提供入口与说明，不猜测 Nextcloud 身份，不承诺已可用。
- 未部署、未改中央或其他工作树、未 sudo、未访问现场账号。
