# W4 R49：修复 Nextcloud 论文详情字段错位

日期：2026-12-18。源码提交 **`93467d3d`**；起点 `7bc1b2b5`；中央归档
`8ea454fd`。只改 A 的 `css/r46/workspace.css`、`tests/r46_ui/real-ui.cjs` 和本报告；
未改 JS、表单、工作流、后端、门户、权限或部署，未推送。保留 R16 未跟踪测试。

## 结论

Nextcloud 的全局 `dl/dt/dd` 样式让详情中的标签和值保持 inline-block：`dt`
继承 130px 固定宽度、右对齐和 12px 内边距，`dt/dd` 没有纵向分组。宽格中短值仍与
标签同行，长作者值被挤到标签下方，空值 `—` 也与有值字段起点不同。

修复限定在 `#lab-papers-r46 .lp-detail .lp-meta-grid`：

- 每组 `div` 改为纵向 flex：标签在上、内容在下，左对齐，间距 2px。
- `dl` 清除 Nextcloud padding；`dt/dd` 清除固定宽度、inline-block、文本右对齐、
  padding、margin 和 float。
- 值使用 `overflow-wrap:anywhere` / `word-break:break-word`，长作者、DOI、项目编号
  可断行；`white-space:pre-wrap` 保留备注换行。
- 空值 `—` 与有值字段使用同一标签/值基线；手机单列不横滚。
- 只覆盖论文详情；表单、弹窗、教师审核/退回、学生提交及工作流不动。

## 修前复现

隔离测试实例使用真实 Nextcloud 34、SQLite 和 Chromium，通过 UI 新建并提交合成论文
“布局长字段验收论文”：

- 作者 12 个中文姓名；DOI 和项目编号为无空格长串；备注三行；刊物/会议空值；
- 学生详情和导师详情均打开；390、1100、1366、1536、1920 五种宽度；
- light/dark 两种主题；共 20 个测量与 20 张截图；
- 测试前启用 dark（本地夹具为 student1 开 dark，测试再通过 Nextcloud 的
  `PUT /ocs/v2.php/apps/theming/api/v1/theme/dark/enable` 为 student2 启用；中央
  8ea 同样走该接口），没有注入 CSS、没有 force 点击；
- 先运行未修复 CSS，`R49_PREFIX=r49-before`，测量全部收集后断言失败，退出 **1**。

### 修前 1366 代表值（学生/导师相同）

| 指标 | 修前 |
|---|---|
| `.lp-meta-grid` 单元宽 | 207px |
| 标签/值左边缘差 | 130px |
| 值相对标签下边缘 | `-43.97px`（部分值压到标签行内） |
| 同行标签起点差 | 3px |
| 同行值起点差 | 40.97px |
| 作者值相对标签 y | +40.97px |
| 发表/刊物/会议值相对标签 y | -3.0px |
| 备注换行 | 被 CSS 折叠，`notesHasNewline=false` |
| 横向溢出 | 0（错位而非溢出） |

20 种组合左边缘差均为 130px，值/标签下边缘最小 `-43.97px`；多列组合的行值起点
最大差 40.97px，说明并非 1366 单点问题。修前截图：
`r49-before-{student,teacher}-{390,1100,1366,1536,1920}-{light,dark}.png`。

## 修后实测

同一合成论文、同一浏览器流程、同一组 20 个视图，修复后全部通过：

| 指标 | 修后 |
|---|---|
| 标签/值左边缘差 | 0px（全部视图） |
| 标签到值上边缘 | 2px |
| 同行标签起点差 | 0px |
| 同行值起点差 | 0px（含空值 `—` 与有值同行） |
| 1366 单元宽 | 207px（布局宽度未被破坏） |
| 长作者/DOI/项目编号 | 允许断行，容器不溢出 |
| 备注 | 保留三行换行，`notesHasNewline=true` |
| 横向溢出 | 页面/网格/详情/值控件全部 0 |
| 学生/导师 | 两者均通过，深浅色均通过 |

修复后同组截图：
`r49-{student,teacher}-{390,1100,1366,1536,1920}-{light,dark}.png`。

本地最终运行：`bash deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_ui/run.sh`
退出 **0**，`real-ui elapsed 201.6s`。测试路径为现有本地 W4 目标目录
`/home/jay1an/coder/target/r48-papers/`，仅保存合成截图；截图内容和测量值见上表。
测试代码对 20 个组合逐一断言 `labelSpread/valueSpread <= 2px`、`leftDelta <= 2px`、
值为下方内容、无横向溢出、备注保留换行、长字段实际断行，并检查至少存在一格
“空值 `—` 与有值字段同行”。测试使用 `R49_PREFIX` 仅用于区分修前证据名。

## 中央临时联调

按任务命令从中央 **`8ea454fd`** 归档 A、Nextcloud、`scripts/review/r46` 到临时目录，
叠加 `7bc1b2b5..HEAD` 的 A 差异后运行：

```bash
cd /home/jay1an/coder/worktrees/w4-round6-joint
C=/home/jay1an/coder/development
export A=deploy/coder-candidate/r45/thesis/lab_papers
export QA="$C/target/review-r45.Q8MXYK2w" NODE_PATH="$C/target/sso-browser.VJsZ5H3b/node_modules"
export PATH="$C/../tools/bin:$PATH" R46_ROUND=3 R46_AUDIT=1
export FONTCONFIG_PATH=/tmp/r46-four.sbYqt4L4 FONTCONFIG_FILE=/tmp/r46-four.sbYqt4L4/fonts.conf
tmp=$(mktemp -d)
git -C "$C" archive 8ea454fd deploy/coder-candidate/r45/thesis deploy/platform/nextcloud scripts/review/r46 | tar -x -C "$tmp"
git diff --binary 7bc1b2b5 HEAD -- "$A" | (cd "$tmp" && git apply -)
(cd "$tmp" && node --test "$A/tests/r46_ui/ui.test.mjs" && C="$tmp" python3 -IBu scripts/review/r46/second.py)
git diff --check 7bc1b2b5 HEAD
```

结果：`second.py` 退出 **0**，**31 PASS / 0 FAIL**，`PASS browser`；静态
`ui.test.mjs` 通过；`git diff --check` 退出 **0**；R49 的 20 个组合全部通过。
中央 8ea 自带真实 withdraw，未恢复或改写 W4 的模拟撤回接口；测试夹具只启用了
dark 主题并创建合成论文。临时目录由 `trap` 清理；本地 `Case.cleanup()` 也清理隔离
实例。没有覆盖中央文件。

## 文件与范围

- `deploy/coder-candidate/r45/thesis/lab_papers/css/r46/workspace.css`：仅有详情
  `.lp-meta-grid` 的布局覆盖。
- `deploy/coder-candidate/r45/thesis/lab_papers/tests/r46_ui/real-ui.cjs`：R49
  合成详情、dark 启用辅助、20 组测量/截图及 R48 回归后的布局断言。
- 本报告。
- 未改 `ui.test.mjs`、`real.py`、JS、PHP、路由、门户、W2 或权限；R48 保存、撤回、
  锁定和并发回归继续通过。

## 未测范围

- 未在生产、真实 Nextcloud、真实账号或真实论文数据上操作；用户原会话截图未读取、
  未提交，复现仅用隔离合成数据。
- 未验证其他浏览器（本轮为 Chromium）；未验证正文粘贴以外的超出本任务范围的移动端
  键盘、缩放或打印布局。
- 中央采用临时归档联调，未合流、未部署、未推送；实际发布时的中央工作树由协调者
  决定。
- 未改变表单/工作流，因此未重新验证 R48 之外的发布器文件摘要或线上回滚；这些属于
  发布验收范围。
- 截图中的合成论文标题、作者、DOI、项目编号和备注均为测试数据，不代表真实论文。
