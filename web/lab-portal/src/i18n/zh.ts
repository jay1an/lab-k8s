// 统一中文文案。协议字段与枚举保持不变，只翻译展示层。
// 时间统一按实验室时区（新加坡）显示，避免预览机器时区造成误读。
import type { ErrorCode } from '../api/types'
import type {
  AccessMode,
  ConnectionKind,
  ConnectionStatus,
  ReasonCode,
  ResourceNode,
  SourceName,
  WorkspaceStatus,
} from '../api/resources-types'

export const LAB_TIME_ZONE = 'Asia/Singapore'
export const LAB_TIME_ZONE_LABEL = '新加坡时间'

export const copy = {
  app: {
    name: '实验室门户',
    pilot: 'Coder 试点',
    version: '门户 0.1 · 公共接口 v1.1 / 资源扩展 v1.2',
    connected: '接口已连接',
    disconnected: '演示数据 · 未连接后台',
    fixture: '演示环境',
    identityBannerTitle: '回环身份候选。',
    identityBannerBody: '身份服务已接入；资源、存储与连接尚未接入，本页只提供中文登录与身份验证。',
    identitySessionTitle: '需要登录',
    identitySessionBody: '请使用本次回环身份候选的合成账号登录；密码只在身份服务中输入，门户不会读取或保存。',
    identitySignIn: '实验室账号登录',
    logout: '退出登录',
    loggingOut: '正在退出…',
    logoutErrorTitle: '退出未完成',
    logoutCoderStage: 'Coder 浏览器会话退出未完成，本地敏感页面已隐藏；请重试。',
    logoutConfigStage: 'Coder 已退出，但身份服务退出参数不可用，IdP 登录可能仍有效。',
    logoutIdpStage: 'Coder 已退出，但身份服务不可达；IdP 登录可能仍有效，请检查网络后重试。',
    logoutRetry: '重试退出',
    logoutSignIn: '实验室账号登录',
    signedOutTitle: '已退出登录',
    signedOutBody: 'Coder 浏览器会话和本次身份服务登录已结束。需要继续使用时请重新登录；本页不会自动再次登录。',
    signedOutLogin: '实验室账号登录',
    signedOutActiveTitle: '当前仍处于登录状态',
    signedOutActiveBody: '没有检测到本浏览器刚完成的完整退出确认。请先回到门户执行退出登录，或继续使用当前会话。',
    signedOutUnconfirmedTitle: '当前未登录',
    signedOutUnconfirmedBody: '未检测到本浏览器刚完成的退出确认（可能被取消或未完成）。如刚退出失败，请回到门户重试；确认退出后可在此重新登录。',
    signedOutBack: '返回门户',
    signedOutUnknownTitle: '无法确认当前登录状态',
    signedOutUnknownBody: '门户无法读取当前会话（网络或服务异常）。这不能视为已退出登录，也不能确认仍是登录状态；请重试。',
    signedOutRetry: '重试',
    reviewBannerTitle: '评审环境。',
    reviewBannerBody: '账号、资源与工作区均为评审数据；操作只影响测试环境，不代表现网集群。',
    previewTitle: '演示模式：合成数据。',
    previewBody: '当前构建未连接 Lab API，页面使用合成数据，操作只影响本浏览器标签页。',
    persona: '演示角色',
    scenario: '数据场景',
  },
  nav: {
    member: '成员',
    admin: '平台管理',
    coder: 'Coder',
    overview: '总览',
    requests: '我的申请',
    grants: '我的授权',
    guide: '试用指南',
    storage: '存储',
    resources: '集群资源',
    workspaces: '我的工作区',
    approvals: '审批',
    users: '用户与额度',
    adminGrants: '授权管理',
    audit: '审计日志',
    coderWorkspaces: 'Coder 工作区',
    templates: '模板',
    coderHint: '终端、SSH 与 IDE 由 Coder 提供。',
  },
  common: {
    refresh: '刷新',
    loading: '加载中…',
    requestResources: '申请资源',
    createWorkspace: '创建工作区',
    backToRequests: '返回申请列表',
    backToOverview: '返回总览',
    backToUsers: '返回用户列表',
    cancel: '取消',
    save: '保存',
    close: '关闭',
    details: '详情',
    all: '全部',
    unknown: '未知',
    unavailable: '暂不可用',
    notConfigured: '未配置',
    notEnabled: '未启用',
    stale: '数据过期',
    retry: '重试',
    copyId: '复制标识',
    copied: '已复制',
    copyCommand: '复制命令',
    commandCopied: '命令已复制',
    selectToCopy: '请手动选择文本复制',
    noData: '暂无数据',
    optional: '选填',
    required: '必填',
    hours: '小时',
    search: '搜索',
    filter: '筛选',
    clearFilters: '清除筛选',
    observedAt: '观测时间',
    generatedAt: '生成时间',
    timeZoneNote: `所有时间均为${LAB_TIME_ZONE_LABEL}（UTC+8）。`,
    sourceStatus: '数据来源',
    readOnly: '只读',
  },
  overview: {
    title: '总览',
    subtitle: '你的权限、额度与存储状态一览。',
    accountDetails: '账户详情',
    stableId: '账户稳定标识（用于存储与授权）',
    suspendedTitle: '账号已停用',
    suspendedBody: '账号处于停用状态，工作区无法启动，新的申请也不会被受理，直到管理员恢复账号。',
    allPoolTitle: '你拥有全池访问权限',
    allPoolBody: '在额度内可直接申请标准 GPU；高性能池在硬件到位前保持关闭。平台管理工具属于独立角色，不随该等级开通。',
    quotaTitle: '额度',
    quotaDesc: '可用量、已用与剩余。',
    poolsTitle: '资源池',
    poolsDesc: '各资源池当前提供的能力。',
    grantsTitle: '有效授权',
    grantsDesc: '已批准给你的限时访问。',
    grantsEmpty: '当前没有生效或待生效的授权。',
    grantsEmptyHint: '需要超出等级的临时 GPU 访问时，可提交资源申请。',
    grantNote: '授权只在有效期内增加访问资格，不预留 GPU；启动工作区时仍会校验额度。',
    nextTitle: '下一步',
    nextDesc: '工作区在 Coder 中运行。',
    nextHeading: '在 Coder 中创建或打开工作区',
    nextBody: 'Coder 提供网页终端、SSH、VS Code、JupyterLab 与端口预览。Home 就绪且额度允许所需规格后，工作区才能启动。',
    openWorkspaces: '打开 Coder 工作区',
    browseTemplates: '浏览模板',
    viewRequests: '查看申请',
    allGrants: '全部授权',
  },
  quota: {
    cpu: 'CPU',
    memory: '内存',
    gpuStandard: '标准 GPU',
    gpuPremium: '高性能 GPU',
    workspaces: '工作区数量',
    scratch: '本地临时存储（Scratch）',
    home: '个人存储 Home',
    limit: '上限',
    used: '已用',
    reserved: '预留',
    remaining: '剩余',
    left: '可用',
    gpus: '张',
    workspacesUnit: '个',
    notEnabledPilot: '本试点未开放',
    notOpen: '未开放',
    footnote: '已用是运行中工作区占用的资源；预留是启动中、已先计入额度，确认后转为已分配。剩余 = 上限 − 已用 − 预留。',
    unknownTitle: '实时用量未知',
    unknownBody: '后端暂时无法读取实时用量。额度仍会显示，但已用与剩余是“未知”，不是 0，也不代表空闲。',
    mixedTitle: '用量为部分估算',
    mixedBody: '部分数字来自上报数据，下一次用量更新前请把剩余量视为估算值。',
    overTitle: '已超出额度',
    overBody: '已用加预留超过至少一项上限。需要该资源的新工作区会被拒绝；运行中的工作区不会被自动停止。',
    scratchOffTitle: '本地临时存储未开放',
    scratchOffBody: '本轮未开放 Scratch，不是空额度；它使用计算节点数据 SSD、按工作区隔离并硬限额，Pod 销毁后回收，不承诺重启/换节点保留。',
  },
  pools: {
    open: '开放',
    closed: '未开放',
    approval: '你的等级需要审批',
    direct: '额度内直接创建 · 无需审批',
    cpuMemory: 'CPU / 内存资源',
    gpuModel: 'GPU 型号',
    allocatedTotal: '已分配 / 总数',
    maxLease: '最长租期',
    requestAccess: '申请访问',
    requestResources: '申请资源',
    createWorkspace: '创建工作区',
    notAvailable: '暂不可用',
    openNote: '开放表示可以提交申请，不代表当前有空闲 GPU。',
    cpuOpenNote: '额度内直接创建，无需审批；额度不足时创建会被拒绝，可停止其它工作区释放占用或联系管理员提额。',
    none: '无',
  },
  home: {
    title: '个人磁盘',
    subtitle: '本人多个工作区共享一份容量；停止或删除工作区不会删除文件。',
    readyTitle: '个人磁盘已就绪',
    readyBody: '个人磁盘已配置完成。启动工作区还需账号正常、额度允许并可使用所选资源池。',
    blockedTitle: '工作区启动被阻止',
    capacity: '容量',
    used: '已用',
    quotaType: '配额类型',
    updated: '更新时间',
    notConfigured: '未配置',
    provisioning: '个人磁盘正在配置，完成后才能启动工作区。',
    failed: '个人磁盘配置失败，需要管理员重试后才能启动工作区。',
    suspended: '个人磁盘已暂停（例如账号冻结期间），无法启动工作区。',
    noCapacity: '管理员尚未配置个人磁盘容量；设置容量后还需完成存储创建。',
    limitSetNotCreated: (size: string) => `个人磁盘额度已设置（${size}），但尚未创建；额度不等于存储已就绪。`,
    processingBody: '个人磁盘任务已提交，正在处理中。完成后才会切换为 READY；处理中不等于创建完成。',
    enforceUnknown: '执行方式未知（尚未验证硬配额）',
    taskSubmitted: '个人磁盘任务已提交，处理中',
    taskSubmittedBody: '个人磁盘仍在处理中；完成后本页会自动刷新。处理中不等于创建完成，也不代表执行器在线。',
    targetLimit: '目标容量',
    actualLimit: '实际生效容量',
    actualUnknown: '尚未确认',
    adjustingTitle: '个人磁盘调整中',
    adjustingBody: (target: string, actual: string) => `目标 ${target}，当前实际生效 ${actual}；调整完成后才会显示已生效。`,
    targetSaved: '目标已保存，等待调整',
    targetSavedBody: '已保存新的目标容量，但存储尚未完成调整；请以实际生效容量为准。',
    effectiveTitle: '个人磁盘已生效',
    effectiveBody: '目标容量与实际生效容量一致，个人磁盘已确认。',
    adjustingLabel: '调整中',
    configuringLabel: '配置中',
    lastError: '最近错误',
    provision: '配置个人磁盘',
    retry: '重试配置',
    submitting: '提交中…',
    provisionNote: '提交个人磁盘配置任务；重复点击不会创建第二个任务。',
    note: '停止与删除只释放计算资源，个人磁盘文件会保留。删除工作区不等于删除个人数据。',
    projectQuota: '项目配额（硬限制）',
    fsQuota: '文件系统配额（硬限制）',
    unknownQuota: '未知',
  },
  requests: {
    title: '我的申请',
    subtitle: '申请超出当前等级的临时访问；批准后会获得限时授权。',
    new: '新建申请',
    listTitle: '申请',
    listDesc: '按提交时间倒序；打开可查看审批结果与关联授权。',
    empty: '还没有申请。',
    emptyHint: '使用“新建申请”申请资源池、GPU 数量或更长租期。额度内的 CPU 访问无需申请。',
    filterAll: '全部',
    filterPending: '待审批',
    filterApproved: '已批准',
    filterRejected: '已拒绝',
    filterCancelled: '已撤回',
    filterExpired: '已过期',
    colRequest: '申请',
    colPool: '资源池',
    colSpec: '授权内容',
    colDuration: '租期',
    colStatus: '状态',
    colActions: '操作',
  },
  requestForm: {
    title: '新建申请',
    subtitle: '申请 GPU 访问、超出等级的 CPU/内存，或更长租期。高性能 GPU 在本试点未开放。',
    homeWarnTitle: 'Home 尚未就绪',
    homeWarnBody: '可以提交申请，但 Home 配置完成前工作区无法启动；审批不会绕过 Home 检查。',
    sectionTitle: '申请内容',
    sectionDesc: '选择资源池与规格；启动工作区时会再校验额度与审批。',
    pool: '资源池',
    duration: '时长',
    durationHint: (max: number) => `该资源池允许 1 至 ${max} 小时。`,
    cpu: 'CPU',
    cpuHint: '按 vCPU 填写，可填 0.5 的倍数。',
    memory: '内存',
    memoryHint: '单位 GiB。',
    gpu: 'GPU 数量',
    gpuStandard: '标准 GPU',
    gpuPremium: '高性能 GPU',
    gpuHint: '仅支持整卡，不切片。',
    cpuNoGpu: 'CPU 申请不包含 GPU。',
    scratch: '本地临时存储（Scratch）',
    scratchValue: '本试点未开放',
    scratchHint: '使用计算节点数据 SSD，按工作区隔离并硬限额；Pod 销毁后回收，不承诺重启或换节点保留。重要结果请写 Home/NAS；本轮未开放。',
    reason: '用途',
    reasonHint: '审批人会看到。请勿填写密钥或隐私数据。',
    reasonPlaceholder: '准备运行什么，为什么需要该资源池或更长租期？',
    summaryLabel: '申请规格',
    approvalNeeded: '你的等级需要审批',
    direct: '你的等级可直接访问',
    poolClosed: '资源池未开放',
    checkForm: '请检查表单',
    submit: '提交申请',
    submitting: '提交中…',
    duplicateNote: '重复点击不会产生重复申请。',
    submittedTitle: '申请已提交',
    submittedDesc: '可在本页或“我的申请”中跟踪审批结果。',
    replayTitle: '已存在等价的待审批申请',
    replayBody: '这与已提交的待审批申请相同，因此没有创建新申请。',
    receivedTitle: '申请已受理',
    receivedBody: '申请正在等待审批；待审批期间可以撤回。',
    viewRequest: '查看申请',
    submitAnother: '再提交一条',
    openCoder: '打开 Coder 工作区',
    statusPending: '待审批',
  },
  requestDetail: {
    title: '申请详情',
    subtitle: '状态、审批结果以及为该申请签发的授权。',
    requestTitle: (id: string) => `申请 ${id}`,
    pool: '资源池',
    spec: '规格',
    duration: '申请时长',
    submitted: '提交时间',
    updated: '最后更新',
    workspace: '关联工作区',
    notBound: '未绑定',
    purpose: '用途',
    decisionTitle: '审批结果',
    decision: '结果',
    decidedAt: '决定时间',
    reason: '说明',
    accessTitle: '访问与到期',
    accessDesc: '批准会签发限时授权，不会预留 GPU。',
    grantIssued: '已签发授权',
    grantIssuedBody: '可在“我的授权”查看有效期与剩余次数。启动工作区仍取决于额度与空闲资源。',
    noGrant: '尚未关联授权。待审批的申请不会带来访问权限。',
    expiryNote: '授权到期或被撤销后，依赖它的新建与重启会被拒绝。本试点不会自动停止运行中的工作区，由管理员评估处理；Home 文件不会因授权到期被删除。',
    withdrawTitle: '撤回申请',
    withdrawDesc: '仅待审批的申请可以撤回。',
    withdraw: '撤回申请',
    withdrawConfirmTitle: '确认撤回该申请？',
    withdrawConfirmBody: '申请将变为“已撤回”，之后可以重新提交。',
    withdrawReason: '撤回说明',
    withdrawReasonHint: '选填，管理员会在审计记录中看到。',
    keepPending: '保留申请',
    withdrawing: '撤回中…',
    withdrawn: '已撤回',
  },
  grants: {
    title: '我的授权',
    subtitle: '已批准给你的限时访问。授权不等于预留 GPU。',
    request: '申请访问',
    howTitle: '授权说明',
    howBody: '授权规定资源池、最大规格与有效期。启动工作区仍需额度、Home 就绪与空闲容量；有效期结束后，依赖该授权的新建与重启会被拒绝。',
    title2: '授权',
    desc: '按签发时间倒序；撤销由管理员执行。',
    empty: '还没有授权。',
    emptyHint: '可申请标准 GPU 的临时访问，或请管理员签发更长租期。',
    expiryTitle: '到期与回收',
    expiryBody: '到期会自动阻止新的启动。本试点不会自动停止运行中的工作区：管理员会评估回收，避免训练任务被静默终止。个人磁盘不会因授权到期被删除。',
    colGrant: '授权',
    colPool: '资源池',
    colSpec: '授权内容',
    colFrom: '生效时间',
    colUntil: '到期时间',
    colUses: '使用次数',
    colState: '状态',
    colActions: '操作',
    uses: (used: number, max: number) => `${used} / ${max} 次`,
    concurrent: (n: number) => `最多 ${n} 个并发`,
    workspaceLabel: (id: string) => `工作区 ${id}`,
  },
  storage: {
    title: '存储',
    subtitle: 'Home 长期保存，公共数据只读，缓存可重建，Scratch 为临时空间。',
    scratchTitle: '本地临时存储（Scratch）',
    scratchDesc: '计算节点数据 SSD，按工作区隔离并硬限额；Pod 销毁后回收。',
    scratchEnabled: (size: string) => `Scratch 额度：${size}`,
    scratchEnabledBody: 'Scratch 是临时空间，停止前请把需要保留的结果复制到 Home。',
    scratchDisabledTitle: '本试点未启用 Scratch',
    scratchDisabledBody: '本轮未开放 Scratch，这不是空额度。它不承诺重启或换节点保留；可丢失的数据才放这里，重要结果写 Home/NAS。',
    scratchAllowance: (size: string) => `服务端当前记录了 ${size} 的 Scratch 额度，但在 Scratch 供给接通前无法使用。`,
    scratchTemporary: '临时：停止或删除后回收，节点故障时可能丢失。',
    scratchNotBackedUp: '不备份：不要把唯一结果放在这里。',
    scratchNodeLocal: '节点本地：其他工作区看不到你的 Scratch。',
    sharedTitle: '公共模型与数据集',
    sharedDesc: '由管理员发布，在所有工作区中只读。',
    paths: '工作区内路径',
    access: '访问方式',
    readOnly: '全部只读，修改会被拒绝。',
    versioning: '版本管理',
    versioningBody: '管理员发布固定版本并校验完整性；内容只能通过发布新版本替换。',
    sharedNote: '公共卷不计入个人磁盘容量。节点上的可重建缓存可能保留副本，但绝不会是唯一副本。',
    cacheTitle: '缓存',
    cacheDesc: '可按需重建的节点本地副本。',
    cacheBody: '缓存根据已发布内容重建，可由管理员淘汰。不要存放个人文件或结果。此处不显示缓存命中率，缺失的数字不代表 0。',
    survivesTitle: '不同操作后的数据',
    colAction: '操作',
    colHome: '个人磁盘',
    colShared: '公共模型/数据集',
    colScratch: 'Scratch',
    stop: '停止工作区',
    delete: '删除工作区',
    otherNode: '在另一节点启动',
    accountRemoval: '账号回收',
    kept: '保留',
    unchanged: '不变',
    reclaimed: '回收',
    newEmpty: '新建，空',
    sameHome: '同一 Home 卷',
    sameVersion: '同一发布版本',
    separate: '独立受控流程',
    survivesNote: '删除工作区只释放计算资源；账号与 Home 数据的删除是独立且受审计的流程，门户不提供该操作。',
  },
  resources: {
    title: '集群资源',
    subtitle: '全部节点的计算资源与逐卡 GPU 状态，只读。',
    computeSummary: '计算节点汇总',
    scopeNote: '汇总只统计计算节点；NAS 为集群外部存储，不加入节点统计。',
    nodeCount: '节点数量',
    readyCount: '就绪节点',
    eligibleCount: '可选为工作区节点',
    gpuCount: '物理 GPU',
    gpuModelRegistered: 'GPU 型号（已登记）',
    gpuOverview: 'GPU 总览',
    byInventoryModel: '按已采集清单分组',
    noGpuRegistered: '未登记 GPU',
    hardwarePending: '集群已登记，硬件信息待采集',
    pendingCollection: '待采集',
    cpuCapacity: 'CPU 容量',
    memoryCapacity: '内存容量',
    allocated: '已分配',
    remaining: '按分配余量',
    usage: '实际使用',
    capacity: '容量',
    allocatable: '可分配容量',
    gpuSummary: 'GPU 张数',
    remainingNote: '“按分配余量”只是可分配容量减已分配的结果，不代表一定能申请：还需节点就绪、未封锁、额度允许，多卡需同一节点并由调度器确认。',
    allocatedNote: '“已分配”包含系统及其他工作负载；不是你的个人用量。',
    nodesTitle: '节点',
    nodesDesc: '按角色、状态和 GPU 型号筛选。',
    filterRole: '角色',
    filterAllocation: 'GPU 分配状态',
    filterModel: 'GPU 型号',
    roleCompute: '计算节点',
    roleControl: '控制节点',
    roleStorage: '存储节点',
    roleOther: '其他',
    roleComputeNote: '接收普通工作区',
    roleControlNote: '控制面节点，不接收普通工作区',
    roleStorageNote: '该角色节点不接收普通工作区',
    roleOtherNote: '其他角色，不接收普通工作区',
    notEligible: '不接收普通工作区',
    eligible: '可作为工作区节点',
    eligibilityUnknown: '是否符合选择条件未知',
    ready: '就绪',
    notReady: '未就绪',
    unknownReady: '就绪状态未知',
    cordoned: '已封锁',
    uncordoned: '可调度',
    expand: '展开逐卡详情',
    collapse: '收起逐卡详情',
    gpuDevices: 'GPU 逐卡',
    gpuDevicesIncomplete: '逐卡列表不完整，以下数据仅供参考',
    telemetryStale: 'GPU 遥测已过期，显存与利用率暂不作当前值。',
    telemetryUnavailable: 'GPU 遥测暂不可用。',
    telemetryUnknown: 'GPU 遥测尚未采集，显存与利用率待采集。',
    schedulingMeter: '调度分配（已分配 / 可分配）',
    measuredMeter: '实测用量（使用 / 容量）',
    requestsNote: '调度分配按 requests 统计；实测用量低不等于可再分配，两者分开显示。',
    vramMeter: '显存',
    utilMeter: '利用率',
    noGpu: '该节点未报告 GPU',
    gpuUnknown: 'GPU 信息未知',
    colIndex: '序号',
    colModel: '型号',
    colMemory: '单卡显存',
    colMemoryUsed: '显存占用',
    colUtil: 'GPU 利用率',
    colAllocation: '分配状态',
    colPermission: 'GPU 等级',
    allocationAllocated: '已分配',
    allocationUnallocated: '未分配',
    allocationUnknown: '未知',
    allocationUnconfirmed: '未确认',
    memoryPair: (total: string, used: string) => `${used} / ${total}`,
    percent: (value: number) => `${value}%`,
    percentUnknown: '未知',
    permissionUnknown: '未知',
    permissionUnset: '未设置',
    permissionUnclassified: '未分类',
    allocationUnknownNote: '逐卡分配采样独立于节点清单与显卡遥测；“未确认”不等于“未分配”，0% 利用率也不改变已分配或占用状态。',
    modelUnknown: '未知型号',
    memoryUnknown: '未知',
    zeroAllocatedNote: '利用率为 0% 但状态为“已分配”时，卡仍被占用。',
    sourceInventory: '节点清单',
    sourceAllocations: '分配统计',
    sourceMetrics: '实际用量',
    sourceGpu: 'GPU 遥测',
    sourceFresh: '最新',
    sourceStale: '数据过期',
    sourceUnavailable: '暂不可用',
    sourceUnknown: '未知',
    sourceReason: '原因',
    sourceTimes: (observed: string, freshUntil: string) => `观测 ${observed} · 有效期至 ${freshUntil}`,
    partialTitle: '部分数据不可用',
    partialPendingTitle: '部分数据待采集',
    partialUnavailableTitle: '部分数据暂不可用',
    partialBody: '各来源独立降级；未知/待采集不会被画成 0，也不会用健康节点的部分数据冒充满分。',
    errorTitle: '资源数据暂不可用',
    errorBody: '资源服务未返回可靠数据。页面不会用演示数据代替，请稍后重试。',
    emptyTitle: '没有匹配的节点',
    emptyHint: '调整角色、型号或分配状态筛选。',
    lastUpdated: (time: string) => `最近一次成功更新：${time}`,
    pollNote: '每 60 秒自动刷新；切换页面或账号后不会复用上一账号的缓存。',
    staleBanner: '当前显示的是上次成功获取的数据，可能已过期。',
  },
  environments: {
    title: '环境目录',
    subtitle: '已发布的工作环境、工具版本与硬件要求；目录来自管理员实际发布。',
    requestNew: '申请新环境',
    detailTitle: '环境详情',
    detailDesc: '版本、工具链与生命周期状态。',
    versionsTitle: '版本',
    versionsDesc: '已发布版本可用于新建；弃用版本不推荐新建，撤销版本阻止新建/重启。',
    publishedAt: '发布时间',
    upgradeTitle: '如何升级',
    upgradeBody: '升级需先停止旧工作区并确认计算资源已释放；随后在同一个 owner/Home 上新建使用新版本的工作区，确认数据可读写后再删除旧工作区定义。当前模板参数不可原地改版，门户不提供假升级按钮。停止/删除工作区只释放 CPU/内存/GPU，Home 文件保留；进程内存和未保存的训练状态不会保留。',
    pendingTitle: '环境目录接口待接入',
    pendingBody: 'W2 的 R15-ENVIRONMENTS 契约尚未落地；本页不会把规划中的镜像显示为可用，申请暂不能提交。',
    catalogTitle: '可用环境',
    catalogDesc: '仅显示已发布且可用于新建工作区的环境版本。',
    emptyTitle: '暂无已发布环境',
    emptyHint: '当前没有可用的镜像目录；请等待管理员完成构建、测试并发布，或先提交环境需求。',
    requestTitle: '申请新环境或升级',
    requestDesc: '说明用途、软件/版本与硬件需求；这是人工处理，不是自动构建。',
    backCatalog: '返回环境目录',
    formTitle: '需求内容',
    formDesc: '管理员会人工审核、构建、测试并登记实际交付版本。',
    purpose: '用途',
    software: '软件与版本',
    base: '参考基础环境',
    notes: '补充说明',
    gpuNeed: '需要 GPU',
    nvccNeed: '需要 nvcc/CUDA 编译',
    submit: '提交需求',
    submitting: '提交中…',
    myRequestsTitle: '我的环境需求',
    myRequestsDesc: '仅本人可见；待审核需求可取消。',
    myRequestsEmpty: '还没有环境需求',
    myRequestsEmptyHint: '提交用途、软件版本与硬件需求后，管理员会人工处理。',
    cancel: '取消待审需求',
    reviewReason: '审核理由',
    deliveredVersion: '交付版本',
    manualNote: '提交后由管理员人工处理；不显示自动构建百分比，也不在门户收集 AI 工具凭据。',
    required: '请填写用途和软件版本。',
    baseRequired: '请填写参考基础环境；无基础环境时需等待契约提供“从零”有效选项。',
    pendingSubmit: '提交接口待 W2 契约接入；当前内容已保留，未提交。',
    adminTitle: '镜像需求审核',
    adminDesc: '人工审核、构建、测试并登记实际交付版本。',
    adminListTitle: '需求列表',
    adminListDesc: '仅 Lab 管理员可见；普通成员请求此接口应返回 403。',
    adminEmpty: '暂无镜像需求',
    adminEmptyHint: '这里列出待审核与处理中需求；没有记录时保持真实空态。',
    manualProcess: '由管理员人工构建、测试并登记，不显示自动构建百分比。',
    reasonRequired: '请填写审核/处理理由。',
    approve: '同意',
    reject: '拒绝',
    startBuild: '开始构建',
    startTest: '开始测试',
    selectVersion: '选择已发布版本',
    markAvailable: '交付并标记可用',
    noPublishedVersions: '还没有已发布版本，无法标记可用；请先登记并发布版本。',
  },
  workspaces: {
    title: '我的工作区',
    subtitle: '仅显示本人工作区与官方连接入口；连接由 Coder 提供。',
    refresh: '刷新',
    listTitle: '工作区',
    listDesc: '状态来自 Coder 的只读观测，时间均为最近一次观测。',
    empty: '还没有工作区。',
    emptyHint: '请前往 Coder 创建；创建与启动仍按原有准入规则执行。',
    openCoder: '打开 Coder 工作区',
    statusRunning: '运行中',
    statusStarting: '启动中',
    statusStopping: '停止中',
    statusStopped: '已停止',
    statusFailed: '失败',
    statusDeleting: '删除中',
    statusDeleted: '已删除',
    statusUnknown: '未知',
    agentConnected: '连接服务在线',
    agentConnecting: '连接服务正在连接',
    agentDisconnected: '连接服务离线',
    agentUnknown: '连接服务状态未知',
    agentExplainer: '连接服务负责工作区终端、SSH 与应用访问；具体工具是否可用以各自状态为准。',
    homeBlockedTitle: 'Home 尚未就绪，创建工作区会失败',
    homeBlockedBody: '管理员需先完成 Home 存储；在 Home 就绪前不要反复到 Coder 点击创建。模板/准入是否可用以 Coder 实际页面为准，门户不承诺审批通过后一定能创建 Pod。',
    observed: (time: string) => `观测于 ${time}`,
    showConnections: '查看连接方式',
    hideConnections: '收起连接方式',
    loadingConnections: '正在读取连接方式…',
    connectionsTitle: '连接方式',
    connectionsDesc: '仅在服务端确认可用时提供直达入口；其他情况会说明原因。',
    kindTerminal: '网页终端',
    kindJupyterlab: 'JupyterLab',
    kindVscodeWeb: '浏览器 VS Code',
    kindVscodeDesktop: '桌面 VS Code',
    kindSsh: 'SSH',
    kindPorts: '端口预览',
    descTerminal: '在浏览器中打开工作区终端。',
    descJupyterlab: '在浏览器中打开 JupyterLab。',
    descVscodeWeb: '在浏览器中打开 VS Code。',
    descVscodeDesktop: '通过 Coder 官方客户端连接桌面 VS Code。',
    descSsh: '复制命令后在终端中执行；门户不会代为执行。',
    descPorts: '预览工作区中运行的端口，仅本人可访问。',
    open: '打开',
    handoff: '前往 Coder 连接',
    handoffNote: '将打开 Coder 官方页面完成连接或选择 Agent；这不代表已连接成功。',
    copySsh: '复制 SSH 命令',
    sshCopied: '命令已复制',
    unavailable: '暂不可用',
    starting: '启动中',
    stoppedState: '工作区已停止',
    notConfigured: '未配置',
    handoffState: '需在 Coder 中操作',
    reason: '说明',
    noConnections: '没有可用的连接方式。',
    statusNote: '只有服务端返回 ready 且目标安全时才会显示“打开”。',
    sessionTitle: '会话已过期',
    notFound: '工作区不存在或不属于当前账号。',
    multiAgent: '该工作区有多个 Agent，请前往 Coder 选择要连接的 Agent。',
    unsafe: '链接校验未通过，已阻止打开。',
    errorTitle: '无法读取工作区',
    errorBody: '工作区服务暂不可用；页面不会显示“已连接”或本地伪造状态。',
    observedNote: '数据为只读观测，不代表终端的实际连通性。',
    coderLanguage: 'Coder 官方页面可能仍为英文，本门户不翻译上游页面。',
  },
  admin: {
    approvalsTitle: '审批队列',
    approvalsDesc: '处理待审批申请。批准会签发限时授权；同一申请只有一次批准会成功。',
    pendingTitle: '待审批',
    pendingDesc: '按提交时间升序。',
    noPending: '没有待审批的申请',
    noPendingHint: '成员提交申请后会出现在这里。',
    review: '审批',
    yourRequest: '你的申请',
    ownBlocked: '不能审批自己的申请',
    ownBlockedTitle: '不能审批自己的申请',
    ownBlockedBody: '需要另一位平台管理员处理。服务端也会拒绝自审批，这不仅是被禁用的按钮。',
    approveTitle: '批准申请',
    rejectTitle: '拒绝申请',
    requestDuration: '申请时长',
    purpose: '用途',
    validFrom: '生效时间',
    validUntil: '到期时间',
    validUntilHint: '超过该时间后授权不可使用。',
    approveInfoTitle: '批准不等于预留',
    approveInfoBody: '授权允许在时间窗口内启动不超过该规格的工作区；启动时仍会校验额度、Home 就绪与空闲容量。',
    decisionReason: '决定说明',
    rejectInstead: '改为拒绝',
    approveInstead: '改为批准',
    approveSubmit: '批准并签发授权',
    rejectSubmit: '拒绝申请',
    submitting: '提交中…',
    approvedNotice: (id: string) => `已批准申请 ${id}，并签发授权。`,
    rejectedNotice: (id: string) => `已拒绝申请 ${id}。`,
    usersTitle: '用户与额度',
    usersDesc: '查看并调整实验室访问。修改等级不会撤销已签发的授权，降级也不会停止运行中的工作区。',
    searchPlaceholder: '搜索用户名或显示名',
    allTiers: '全部等级',
    members: '成员',
    membersDesc: '额度是权限上限，不是预留。',
    noUsers: '没有匹配的用户',
    colUser: '用户',
    colTier: '等级',
    colAccount: '账号',
    colLimits: '额度',
    colHome: 'Home',
    colActions: '操作',
    manage: '管理',
    active: '正常',
    suspended: '停用',
    manageTitle: '管理成员',
    manageDesc: '调整等级、账号状态与额度上限，所有更改都会记入审计。',
    currentUse: '当前用量',
    currentUseDesc: '该成员当前的资源占用。',
    tierTitle: '等级与额度',
    tierDesc: '留空表示“未配置”，不会变成 0。修改等级不影响已签发的授权。',
    saved: '已保存',
    savedBody: '新额度将用于之后的准入判断。',
    tier: '等级',
    tierHint: '高级等级永远不代表平台管理员。',
    accountStatus: '账号状态',
    cpuLimit: 'CPU 上限',
    cpuLimitHint: '单位 vCPU，留空表示未配置。',
    memoryLimit: '内存上限',
    gpuStandardLimit: '标准 GPU 上限',
    gpuPremiumLimit: '高性能 GPU 上限',
    gpuPremiumHint: '没有高性能硬件时保持为 0。',
    workspaceLimit: '并发工作区数',
    homeCapacity: '个人磁盘容量',
    homeCapacityHint: '单位 GiB，支持 MiB 对齐的小数；这是目标上限，保存后需等待实际生效。',
    homeActualHint: '当前实际生效容量',
    homeCannotUnset: '已创建的 Home 不能通过留空或 0 解除硬限制；请设置正数目标。',
    homeBelowUsed: '目标上限不能小于 Home 已用容量；请先清理或选择更大的容量。',
    homeBusy: '当前有工作区使用或已有调整任务，需先停止相关工作区；以后端结果为准。',
    homeTargetSaved: '目标已保存，Home 尚未创建；存储未发生变更。',
    homeAdjusting: '已提交容量调整，处理中；完成前不会显示已生效。',
    saveFailed: '保存失败，请保留输入并重试。',
    changeReason: '变更原因',
    changeReasonHint: '审计必填。',
    saveEntitlement: '保存额度',
    downgradeNote: '降级不会停止运行中的工作区；超额度用量会提示给成员。',
    storageTitle: '个人磁盘配置',
    storageDesc: '为该成员配置个人磁盘容量；重复提交会复用进行中的任务。',
    setupTask: (id: string) => `历史个人磁盘任务 ${id}；仅历史记录，不是当前任务。`,
    grantsTitle: '授权管理',
    grantsDesc: '查看并撤销临时访问。撤销会阻止新的启动与重启；本试点不会自动停止运行中的工作区。',
    grantsSection: '授权',
    grantsSectionDesc: '撤销不会删除 Home 文件或额度记录。',
    revoke: '撤销',
    revokeTitle: '撤销授权',
    revokeReason: '撤销原因',
    revokeReasonHint: '会记入审计日志。',
    revokeSubmit: '撤销授权',
    revoking: '撤销中…',
    revokedNotice: (id: string) => `已撤销授权 ${id}，依赖它的新建与重启将被拒绝。`,
    revokeInfoTitle: '撤销的影响',
    revokeInfoBody: '依赖该授权的新建与重启会立即被拒绝。本试点不会自动停止运行中的工作区，由管理员另行评估回收；Home 文件不会被删除。',
    colMember: '成员',
    auditTitle: '审计日志',
    auditDesc: '决策与变更的追加记录。',
    auditSection: '事件',
    auditSectionDesc: '最新在前。',
    allActions: '全部动作',
    colWhen: '时间',
    colAction: '动作',
    colActor: '操作者',
    colSubject: '对象用户',
    colResource: '资源',
    colDecision: '决定',
    colReason: '说明',
  },
  errors: {
    unreachable: '无法连接 Lab API',
    unreachableBody: '请检查网络后重试。页面不会用演示数据代替。',
    session: '会话已过期',
    sessionBody: '请重新通过 Coder 登录后打开本页。门户不会读取或保存你的会话令牌。',
    permission: '没有权限',
    permissionBody: '当前账号无权执行该操作。计算等级（包括全池成员）不代表平台管理员。',
    notFound: '未找到',
    notFoundBody: '对象不存在，或不属于当前账号。',
    unavailable: '服务暂不可用',
    unavailableBody: 'Lab API 暂时不可用，请稍后重试。',
    rateLimited: '请求过多',
    rateLimitedBody: '请稍后再试。',
    generic: '操作未完成',
    genericBody: '页面没有假装成功，也没有修改本地状态。',
    retryHint: '该错误通常可以重试；写操作的幂等由服务端保证。',
    requestId: '请求编号',
    code: '错误代码',
    http: 'HTTP',
    signIn: '实验室账号登录',
    adminRequired: '需要平台管理员权限',
    adminRequiredBody: '该页面仅限平台管理员。计算等级（包括全池成员）不会获得管理权限；后端也会拒绝。',
    pageNotFoundTitle: '页面不存在',
    pageNotFoundBody: '链接可能已过期，或对象已被删除。',
    loadFailed: '加载失败',
  },
  preview: {
    label: '演示数据',
    scenarioFresh: '正常',
    scenarioDegraded: '部分来源故障',
    scenarioUnknown: '分配未知',
    scenarioUnsafe: '不安全链接样例',
    scenarioExpired: '数据过期',
    scenarioExpiredFailing: '过期且刷新失败',
    scenarioFailing: '刷新失败',
    scenarioSession: '会话失效',
    scenarioStopped: '刷新后停止',
  },
}

export function tierLabelZh(tier: string): string {
  switch (tier) {
    case 'basic':
      return '基础成员'
    case 'gpu':
      return 'GPU 成员'
    case 'advanced':
      return '全池成员'
    default:
      return tier
  }
}

export function poolLabelZh(pool: string | undefined): string {
  switch (pool) {
    case 'cpu':
      return 'CPU 池'
    case 'gpu-standard':
      return '标准 GPU 池'
    case 'gpu-premium':
      return '高性能 GPU 池'
    case 'system':
      return '系统池'
    default:
      return pool ?? copy.common.unknown
  }
}

export function requestStatusZh(status: string): string {
  switch (status) {
    case 'PENDING':
      return '待审批'
    case 'APPROVED':
      return '已批准'
    case 'REJECTED':
      return '已拒绝'
    case 'CANCELLED':
      return '已撤回'
    case 'EXPIRED':
      return '已过期'
    default:
      return status
  }
}

export function grantStateZh(state: string): string {
  switch (state) {
    case 'SCHEDULED':
      return '待生效'
    case 'ACTIVE':
      return '生效中'
    case 'EXPIRED':
      return '已过期'
    case 'REVOKED':
      return '已撤销'
    case 'EXHAUSTED':
      return '已用尽'
    default:
      return state
  }
}

export function homeStatusZh(status: string): string {
  switch (status) {
    case 'NOT_CONFIGURED':
      return '未配置'
    case 'PROVISIONING':
      return '配置中'
    case 'READY':
      return '就绪'
    case 'FAILED':
      return '失败'
    case 'SUSPENDED':
      return '已暂停'
    default:
      return status
  }
}

export function workspaceStatusZh(status: WorkspaceStatus): string {
  switch (status) {
    case 'running':
      return copy.workspaces.statusRunning
    case 'starting':
      return copy.workspaces.statusStarting
    case 'stopping':
      return copy.workspaces.statusStopping
    case 'stopped':
      return copy.workspaces.statusStopped
    case 'failed':
      return copy.workspaces.statusFailed
    case 'deleting':
      return copy.workspaces.statusDeleting
    case 'deleted':
      return copy.workspaces.statusDeleted
    default:
      return copy.workspaces.statusUnknown
  }
}

export function agentStatusZh(status: string): string {
  switch (status) {
    case 'connected':
      return copy.workspaces.agentConnected
    case 'connecting':
      return copy.workspaces.agentConnecting
    case 'disconnected':
      return copy.workspaces.agentDisconnected
    default:
      return copy.workspaces.agentUnknown
  }
}

export function roleZh(role: ResourceNode['role']): string {
  switch (role) {
    case 'compute':
      return copy.resources.roleCompute
    case 'control':
      return copy.resources.roleControl
    case 'storage':
      return copy.resources.roleStorage
    default:
      return copy.resources.roleOther
  }
}

export function sourceNameZh(source: SourceName): string {
  switch (source) {
    case 'inventory':
      return copy.resources.sourceInventory
    case 'allocations':
      return copy.resources.sourceAllocations
    case 'metrics':
      return copy.resources.sourceMetrics
    default:
      return copy.resources.sourceGpu
  }
}

export function connectionKindZh(kind: ConnectionKind): string {
  switch (kind) {
    case 'terminal':
      return copy.workspaces.kindTerminal
    case 'jupyterlab':
      return copy.workspaces.kindJupyterlab
    case 'vscode_web':
      return copy.workspaces.kindVscodeWeb
    case 'vscode_desktop':
      return copy.workspaces.kindVscodeDesktop
    case 'ssh':
      return copy.workspaces.kindSsh
    default:
      return copy.workspaces.kindPorts
  }
}

export function connectionDescZh(kind: ConnectionKind): string {
  switch (kind) {
    case 'terminal':
      return copy.workspaces.descTerminal
    case 'jupyterlab':
      return copy.workspaces.descJupyterlab
    case 'vscode_web':
      return copy.workspaces.descVscodeWeb
    case 'vscode_desktop':
      return copy.workspaces.descVscodeDesktop
    case 'ssh':
      return copy.workspaces.descSsh
    default:
      return copy.workspaces.descPorts
  }
}

export function connectionStatusZh(status: ConnectionStatus): string {
  switch (status) {
    case 'ready':
      return '可用'
    case 'starting':
      return copy.workspaces.starting
    case 'stopped':
      return copy.workspaces.stoppedState
    case 'not_configured':
      return copy.workspaces.notConfigured
    case 'handoff':
      return copy.workspaces.handoffState
    default:
      return copy.workspaces.unavailable
  }
}

export function reasonZh(code: ReasonCode | null): string | null {
  if (!code) return null
  switch (code) {
    case 'workspace_stopped':
      return '工作区已停止，请先在 Coder 中启动。'
    case 'workspace_starting':
      return '工作区正在启动，请稍候。'
    case 'workspace_stopping':
      return '工作区正在停止。'
    case 'workspace_unavailable':
      return '工作区当前不可用。'
    case 'agent_connecting':
      return 'Agent 正在连接，请稍候。'
    case 'agent_disconnected':
      return 'Agent 未连接，请前往 Coder 检查。'
    case 'agent_selection_required':
      return copy.workspaces.multiAgent
    case 'app_not_configured':
      return '该应用未在此工作区配置。'
    case 'app_starting':
      return '应用正在启动，请稍候。'
    case 'app_unhealthy':
      return '应用健康检查未通过。'
    case 'capability_unknown':
      return '当前无法确认该能力。'
    case 'official_handoff_required':
      return '需要前往 Coder 官方页面完成连接。'
    case 'safe_target_unavailable':
      return '安全目标不可用，已阻止打开。'
    case 'cli_setup_required':
      return '需要先完成 Coder CLI 配置。'
    default:
      return null
  }
}

export function accessModeZh(mode: AccessMode): string {
  switch (mode) {
    case 'direct':
      return '官方直达'
    case 'coder_handoff':
      return '前往 Coder'
    case 'instruction':
      return '按命令操作'
    default:
      return '无入口'
  }
}

const errorCodeZh: Partial<Record<ErrorCode, { title: string; body: string }>> = {
  ACCESS_DENIED: { title: copy.errors.permission, body: '当前账号无权执行该操作，或该对象不属于当前账号。' },
  UNAUTHENTICATED: { title: copy.errors.session, body: copy.errors.sessionBody },
  NOT_FOUND: { title: copy.errors.notFound, body: copy.errors.notFoundBody },
  VALIDATION_FAILED: { title: '输入有误', body: '请检查填写内容后重试。' },
  CONFLICT: { title: '状态冲突', body: '对象状态已变化，请刷新后重试。' },
  IDEMPOTENCY_MISMATCH: { title: '重复请求不一致', body: '相同幂等标识提交了不同内容，请刷新后重新提交。' },
  APPROVAL_REQUIRED: { title: '需要审批', body: '该资源池或规格需要管理员批准。' },
  QUOTA_EXCEEDED: { title: '超出额度', body: '所需资源超过当前额度，请调整规格或申请额度。' },
  HOME_NOT_READY: { title: 'Home 未就绪', body: '个人存储尚未配置完成，工作区暂时无法启动。' },
  GRANT_EXPIRED: { title: '授权已过期', body: '该授权已到期，请重新申请。' },
  GRANT_REVOKED: { title: '授权已撤销', body: '该授权已被管理员撤销。' },
  STORAGE_UNAVAILABLE: { title: '存储不可用', body: '存储服务暂时不可用，请稍后重试。' },
  NO_CAPACITY: { title: '资源不足', body: '当前没有可用容量，请稍后重试或调整规格。' },
  RATE_LIMITED: { title: copy.errors.rateLimited, body: copy.errors.rateLimitedBody },
  UNAVAILABLE: { title: copy.errors.unavailable, body: copy.errors.unavailableBody },
  INTERNAL: { title: '服务内部错误', body: '服务端处理失败，请稍后重试。' },
}

export function errorCopy(error: { code?: string; status?: number; message?: string } | null): { title: string; body: string; code?: string } {
  if (!error) return { title: copy.errors.generic, body: copy.errors.genericBody }
  if (error.code && error.code in errorCodeZh) {
    const mapped = errorCodeZh[error.code as ErrorCode]!
    return { title: mapped.title, body: mapped.body, code: error.code }
  }
  if (error.status === 0) return { title: copy.errors.unreachable, body: copy.errors.unreachableBody, code: 'NETWORK' }
  if (error.status === 401) return { title: copy.errors.session, body: copy.errors.sessionBody, code: 'UNAUTHENTICATED' }
  if (error.status === 403) return { title: copy.errors.permission, body: copy.errors.permissionBody, code: 'ACCESS_DENIED' }
  if (error.status === 404) return { title: copy.errors.notFound, body: copy.errors.notFoundBody, code: 'NOT_FOUND' }
  if (error.status && error.status >= 500) return { title: copy.errors.unavailable, body: copy.errors.unavailableBody, code: 'UNAVAILABLE' }
  return { title: copy.errors.generic, body: copy.errors.genericBody, code: error.code }
}
