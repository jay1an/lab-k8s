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
    signedOutBody: '已退出 Coder 和实验室统一登录。',
    signedOutLogin: '实验室账号登录',
    signedOutActiveTitle: '当前仍处于登录状态',
    signedOutActiveBody: '如需切换账号，请先返回门户退出登录。',
    signedOutUnconfirmedTitle: '当前未登录',
    signedOutUnconfirmedBody: '尚未确认统一登录是否已退出。如需退出，请返回门户重试。',
    signedOutBack: '返回门户',
    signedOutUnknownTitle: '无法确认当前登录状态',
    signedOutUnknownBody: '请检查网络后重试。',
    signedOutRetry: '重试',
    reviewBannerTitle: '评审环境。',
    reviewBannerBody: '账号、资源与工作区均为评审数据；操作只影响测试环境，不代表现网集群。',
    previewTitle: '演示模式：合成数据。',
    previewBody: '当前构建未连接 Lab API，页面使用合成数据，操作只影响本浏览器标签页。',
    persona: '演示角色',
    scenario: '数据场景',
  },
  nav: {
    admin: '平台管理',
    coder: 'Coder',
    overview: '总览',
    requests: '我的申请',
    grants: '我的授权',
    guide: '使用指南',
    resources: '集群资源',
    workspaces: '我的工作区',
    approvals: '审批',
    users: '用户与额度',
    adminGrants: '授权管理',
    audit: '审计日志',
    coderWorkspaces: 'Coder 工作区',
    templates: '模板',
  },
  common: {
    refresh: '刷新',
    loading: '加载中…',
    backToOverview: '返回总览',
    cancel: '取消',
    close: '关闭',
    details: '详情',
    unknown: '未知',
    notConfigured: '未配置',
    retry: '重试',
    copyId: '复制标识',
    copied: '已复制',
    selectToCopy: '请手动选择文本复制',
    search: '搜索',
  },
  overview: {
    title: '总览',
    accountDetails: '账户详情',
    stableId: '账号编号',
    suspendedTitle: '账号已停用',
    suspendedBody: '账号处于停用状态，工作区无法启动，新的申请也不会被受理，直到管理员恢复账号。',
    allPoolTitle: '你拥有全池访问权限',
  },
  quota: {
    cpu: 'CPU',
    memory: '内存',
    gpuStandard: '标准 GPU',
    gpuPremium: '高性能 GPU',
    workspaces: '工作区数量',
    limit: '上限',
    used: '已用',
    reserved: '预留',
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
  },
  pools: {
    open: '开放',
    closed: '未开放',
    approval: '你的等级需要审批',
    direct: '额度内直接创建 · 无需审批',
    cpuMemory: 'CPU / 内存资源',
    maxLease: '最长租期',
    requestAccess: '申请访问',
    requestResources: '申请资源',
    createWorkspace: '创建工作区',
    notAvailable: '暂不可用',
    cpuOpenNote: '额度内直接创建，无需审批；额度不足时创建会被拒绝，可停止其它工作区释放占用或联系管理员提额。',
  },
  home: {
    title: '个人磁盘',
    subtitle: '你的工作区共用这块磁盘。',
    readyTitle: '个人磁盘已就绪',
    readyBody: '可以在工作区内访问个人文件。',
    blockedTitle: '工作区启动被阻止',
    used: '已用',
    quotaType: '配额类型',
    updated: '更新时间',
    notConfigured: '未配置',
    provisioning: '个人磁盘正在配置，完成后才能启动工作区。',
    failed: '个人磁盘配置失败，需要管理员重试后才能启动工作区。',
    suspended: '个人磁盘已停用，请联系管理员。',
    noCapacity: '请联系管理员设置容量并创建个人盘。',
    limitSetNotCreated: (size: string) => `个人磁盘额度已设置（${size}），磁盘尚未创建。`,
    processingBody: '完成后页面会自动更新。',
    enforceUnknown: '执行方式未知（尚未验证硬配额）',
    taskSubmitted: '个人磁盘任务已提交，处理中',
    targetLimit: '目标容量',
    actualLimit: '实际生效容量',
    actualUnknown: '尚未确认',
    adjustingTitle: '个人磁盘调整中',
    adjustingBody: (target: string, actual: string) => `正在从 ${actual} 调整到 ${target}。`,
    targetSaved: '目标已保存，等待调整',
    targetSavedBody: '容量调整完成前，仍使用原容量。',
    effectiveTitle: '个人磁盘已生效',
    adjustingLabel: '调整中',
    configuringLabel: '配置中',
    lastError: '最近错误',
    provision: '配置个人磁盘',
    retry: '重试配置',
    submitting: '提交中…',
    provisionNote: '提交个人磁盘配置任务；重复点击不会创建第二个任务。',
    note: '停止或删除工作区后，个人盘文件会保留。',
    projectQuota: '项目配额（硬限制）',
    fsQuota: '文件系统配额（硬限制）',
    unknownQuota: '未知',
  },
  requests: {
    title: '我的申请',
    new: '新建申请',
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
    colGrant: '授权',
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
  resources: {
    title: '集群资源',
    computeSummary: '计算节点汇总',
    gpuModelRegistered: 'GPU 型号（已登记）',
    filterRole: '角色',
    filterAllocation: 'GPU 分配状态',
    filterModel: 'GPU 型号',
    roleCompute: '计算节点',
    roleControl: '控制节点',
    roleStorage: '存储节点',
    roleOther: '其他',
    notEligible: '不接收普通工作区',
    gpuDevicesIncomplete: '逐卡列表不完整，以下数据仅供参考',
    telemetryStale: 'GPU 遥测已过期，显存与利用率暂不作当前值。',
    telemetryUnavailable: 'GPU 遥测暂不可用。',
    telemetryUnknown: 'GPU 遥测尚未采集，显存与利用率待采集。',
    gpuUnknown: 'GPU 信息未知',
    allocationUnknown: '未知',
    allocationUnconfirmed: '未确认',
    permissionUnclassified: '未分类',
    sourceInventory: '节点清单',
    sourceAllocations: '分配统计',
    sourceMetrics: '实际用量',
    sourceGpu: 'GPU 遥测',
    sourceFresh: '最新',
    sourceStale: '数据过期',
    sourceUnavailable: '暂不可用',
    sourceUnknown: '未知',
    partialPendingTitle: '部分数据待采集',
    partialUnavailableTitle: '部分数据暂不可用',
    emptyTitle: '没有匹配的节点',
    emptyHint: '调整角色、型号或分配状态筛选。',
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
    pendingTitle: '环境目录暂不可用',
    pendingBody: '当前无法读取可用环境；仍可提交环境需求。',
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
    baseRequired: '请选择或填写参考基础环境。',
    pendingSubmit: '当前为演示模式，内容已保留，未提交。',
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
    showConnections: '查看连接方式',
    hideConnections: '收起连接方式',
    connectionsTitle: '连接方式',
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
    copySsh: '复制 SSH 命令',
    sshCopied: '命令已复制',
    unavailable: '暂不可用',
    starting: '启动中',
    stoppedState: '工作区已停止',
    notConfigured: '未配置',
    handoffState: '需在 Coder 中操作',
    multiAgent: '该工作区有多个 Agent，请前往 Coder 选择要连接的 Agent。',
    unsafe: '链接校验未通过，已阻止打开。',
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
    homeBusy: '请先停止工作区，等待排队或运行中的训练、磁盘调整结束后再试。',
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
    unreachable: '无法连接门户',
    unreachableBody: '请检查实验室网络或 Tailscale 连接，再试一次。',
    session: '会话已过期',
    sessionBody: '请重新登录实验室账号。',
    permission: '没有权限',
    permissionBody: '当前账号没有操作权限。',
    notFound: '未找到',
    notFoundBody: '该内容已移除，或当前账号无法查看。',
    unavailable: '服务暂不可用',
    unavailableBody: '请稍后重试。如果仍然打不开，可将技术详情里的请求编号发给管理员。',
    rateLimited: '请求过多',
    rateLimitedBody: '请稍等片刻再试。',
    generic: '操作未完成',
    genericBody: '请刷新页面，确认当前状态后再试。',
    requestId: '请求编号',
    code: '错误代码',
    http: 'HTTP',
    signIn: '实验室账号登录',
    adminRequired: '需要平台管理员权限',
    adminRequiredBody: '请使用管理员账号登录，或联系平台管理员。',
    pageNotFoundTitle: '页面不存在',
    pageNotFoundBody: '请检查页面地址，或从总览重新进入。',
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
    case 'IN_USE':
      return '任务使用中'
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
  ACCESS_DENIED: { title: copy.errors.permission, body: '请确认登录的是有权限的实验室账号。' },
  UNAUTHENTICATED: { title: copy.errors.session, body: copy.errors.sessionBody },
  NOT_FOUND: { title: copy.errors.notFound, body: copy.errors.notFoundBody },
  VALIDATION_FAILED: { title: '输入有误', body: '请检查填写内容后重试。' },
  CONFLICT: { title: '状态冲突', body: '状态已更新，请刷新后重试。' },
  IDEMPOTENCY_MISMATCH: { title: '重复请求不一致', body: '上次提交的内容与本次不同。请先刷新页面，确认提交结果。' },
  APPROVAL_REQUIRED: { title: '需要审批', body: '该资源池或规格需要管理员批准。' },
  QUOTA_EXCEEDED: { title: '超出额度', body: '所需资源超过当前额度，请调整规格或申请额度。' },
  HOME_NOT_READY: { title: '个人盘尚未就绪', body: '个人存储尚未配置完成，工作区暂时无法启动。' },
  GRANT_EXPIRED: { title: '授权已过期', body: '该授权已到期，请重新申请。' },
  GRANT_REVOKED: { title: '授权已撤销', body: '该授权已被管理员撤销。' },
  STORAGE_UNAVAILABLE: { title: '存储不可用', body: '存储服务暂时不可用，请稍后重试。' },
  NO_CAPACITY: { title: '资源不足', body: '当前没有可用容量，请稍后重试或调整规格。' },
  RATE_LIMITED: { title: copy.errors.rateLimited, body: copy.errors.rateLimitedBody },
  UNAVAILABLE: { title: copy.errors.unavailable, body: copy.errors.unavailableBody },
  INTERNAL: { title: '服务内部错误', body: '服务端处理失败，请稍后重试。' },
}

export function errorCopy(error: {
  code?: string; status?: number; message?: string; details?: Record<string, unknown>; uncertainWrite?: boolean
} | null): { title: string; body: string; code?: string } {
  if (!error) return { title: copy.errors.generic, body: copy.errors.genericBody }
  if (error.uncertainWrite) {
    return { title: '暂时无法确认操作结果', body: '请先刷新并核对结果，避免重复提交。', code: error.code }
  }
  if (error.code === 'CONFLICT' && error.details?.reason === 'member_pending') {
    return { title: '账号尚未开通', body: '请稍后重试。如果仍然无法进入，请联系管理员继续创建账号。', code: error.code }
  }
  if (error.code === 'CONFLICT' && error.details?.reason === 'member_changed') {
    return { title: '账号信息有变动', body: '请联系管理员核对账号和师生身份，确认后再重试。', code: error.code }
  }
  if (error.code && Object.hasOwn(errorCodeZh, error.code)) {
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
