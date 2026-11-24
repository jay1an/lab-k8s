# 原W2：只补settings遗漏的一处转换

原工作树w2-round6-auth-evidence；读W5-R21K。报告声称GET/PUT settings已过滤，实际homeBackupSettingsView仍有`var active, latest any`并直接赋值`items[i]`，这就是残留12个内部字段的来源。

仅在该函数ListHomeBackups成功后，删除原始active/latest循环，复用已有`_, active, latest := publicHomeBackupItems(items)`；后面的target和返回键保持。不要新造第三套DTO，不改内部claim/report、DAO或其它已过路由。

用实际RUNNING任务（内部lease/worker非空）请求GET和PUT /me/home/backup-settings，递归断言active/latest无attempt/lease_id/lease_until/leased_until/worker_id/claim/volume；target/成功时间仍正确。提交小ref，短报W2-R21L。不要只测列表或空settings后宣布全过；无现场/下载/旧全矩阵。
