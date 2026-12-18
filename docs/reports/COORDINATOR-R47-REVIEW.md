# R47 首轮隔离验收

中央 f8d0c155 叠加 W4 eedc58f5..d4d48770，报告 fb3184e8。门户六个文件按差异合入 b4ef5f23，逐文件与验收副本比对一致。论文界面未合入。无生产、NAS 或账号变更。[W4 修复任务](../coordination/workers/r47-papers-02/W4.md)

## 结果

- 门户 typecheck、9 项测试、隔离生产构建及包检查通过。构建使用显式来源引用，临时目录无 Git 元数据，构建标记 verified=false，不作为发布包。合入后中央复测 9/9。JS 中保留 Nextcloud，无 lab_papers 或论文归档。
- 临时 Nextcloud、SQLite、合成用户、Chromium，使用文泉驿中文字体，启用测试学生深色主题。R46_ROUND=3 R46_AUDIT=1。静态测试及 second.py 31 PASS，退出 0。含目录上传、个人与公共库导入、刷新恢复、送审退回补交、审批、导出、101 MiB 摘要、权限撤销。未测试正式账号、真机键盘或生产归档。
- [浅色](evidence/r47-review/r47-light-desktop-basic.png) · [深色](evidence/r47-review/r47-dark-desktop-basic.png) · [上传](evidence/r47-review/r47-upload-light.png) · [窄屏上传](evidence/r47-review/r47-light-mobile-upload.png) · [窄屏确认](evidence/r47-review/r47-dark-mobile-confirm.png)。原始截图，upload-light 为夹具旧命名，实际深色。表单错位与长 UID 已解决。上传动作过多，同一文件重复显示，手机操作按钮散落两行，深色删除文字难辨，确认页合计重复。准备投稿仍展示发表日期。
- 同名导师选择项均只显示同名提示，无法区分。源码审查发现，未在真实重名账号复现。

## 阻断合流的实测错误

第二次独立启动相同临时夹具，保留 real-ui.cjs 的登录和交互助手，将主流程替换为下文。甲停留在核对页，乙保存标题后甲仍显示旧标题，甲点击提交后弹窗关闭，导师列表实际出现“乙页修改未核对”。浏览器断言失败，退出 1。临时环境均已清理。仅用重复的 31 项通过结果无法证明该场景正确。

workspace.js 的 nextBasic、saveWizardMeta 和 submitWizard 在写操作前直接取最新 revision，绕开了用户所见版本与服务端版本的冲突检查。V2Controller.php 的 save 和 submit 已有版本检查。下面是本轮复现片段，回归时应加正向等待及刷新确认，避免因导师列表尚未加载产生假通过。

```js
    const student=await login('student1',studentPass,false,'light'), sp=student.page
    await sp.getByRole('button',{name:'新建论文'}).click()
    await sp.locator('dialog textarea[name=title]').fill('甲页确认的标题')
    await nextBasic(sp)
    await addFile(sp,'正文.txt','paper')
    await fillReasons(sp,'理论研究无数据','仅理论证明')
    await nextConfirm(sp)
    assert((await sp.locator('dialog').innerText()).includes('甲页确认的标题'))
    const other=await student.ctx.newPage()
    other.setDefaultTimeout(15000)
    await other.goto(base+'/index.php/apps/lab_papers/',{waitUntil:'domcontentloaded'})
    await openPaper(other,'甲页确认的标题')
    await other.getByRole('button',{name:'继续编辑并提交'}).click()
    await other.locator('dialog textarea[name=title]').fill('乙页修改未核对')
    await nextBasic(other)
    console.log('second tab saved; first tab still shows original', (await sp.locator('dialog').innerText()).includes('甲页确认的标题'))
    await sp.locator('dialog').getByRole('button',{name:/提交给|提交审核/}).click()
    await sp.waitForTimeout(1200)
    console.log('first confirmation still open',await sp.locator('dialog').count())
    const teacher=await login('student2',teacherPass,false,'light')
    await teacher.page.waitForTimeout(1100)
    console.log('teacher titles',await teacher.page.locator('.lp-item-title').allTextContents())
    assert.equal(await teacher.page.getByText('乙页修改未核对',{exact:true}).count(),0,'unreviewed title submitted')
```
