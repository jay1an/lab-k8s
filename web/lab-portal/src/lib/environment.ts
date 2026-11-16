export type PortalEnvironment = 'production' | 'review' | 'demo' | 'identity'

/**
 * 部署环境标识与演示能力开关。`live` 只表示网页通过 HTTP 访问后台，
 * 不能推断为正式环境；正式/评审由构建配置显式声明。
 */
export const PORTAL_ENVIRONMENT: PortalEnvironment = (() => {
  const value = import.meta.env.VITE_PORTAL_ENV
  if (value === 'review' || value === 'demo' || value === 'identity' || value === 'production') return value
  return 'production'
})()

export const IS_REVIEW = PORTAL_ENVIRONMENT === 'review'
export const IS_IDENTITY = PORTAL_ENVIRONMENT === 'identity'

/**
 * 正式候选构建关闭 fixture；即使显式 `?mode=fixture` 也不会加载合成数据。
 * 开发、测试和评审构建可显式开启。
 */
export const FIXTURE_ALLOWED =
  import.meta.env.VITE_ALLOW_FIXTURE === 'true' || import.meta.env.DEV || import.meta.env.MODE === 'test'

export function environmentLabel(): string {
  switch (PORTAL_ENVIRONMENT) {
    case 'review':
      return '评审环境'
    case 'demo':
      return '演示环境'
    case 'identity':
      return '回环身份候选'
    default:
      return '生产候选'
  }
}
