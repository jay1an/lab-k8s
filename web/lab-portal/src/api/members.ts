import { sameTemplate, validTemplateRef } from './resourceTemplates'
import { readServices, readOptions, sameOptions, type Services, type StudentOptions } from './studentServices'
import { studentSetup } from './studentSetup'
import type { components } from './members-schema'

type Schema = components['schemas']

export type MemberNameChange = Schema['MemberNameChange']
export type MemberNameResult = Schema['MemberNameResult']
export type MemberDraft = Schema['MemberDraft']

export type MemberRole = MemberDraft['role']
export type MemberProfile = MemberDraft['profile']
export type CreatedMember = Omit<Schema['CreatedMember'], 'services'> & { services?: StudentOptions }
export type MemberDirectory = Omit<Schema['MemberDirectory'], 'services' | 'items'> & {
  items: CreatedMember[]
  services?: Services
}

const validID = (id: unknown) => typeof id === 'string' && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(id)
const invalid = () => new Error('无法确认账号状态，请刷新。')

function member(raw: unknown): CreatedMember {
  const item = raw as Schema['CreatedMember'] | null
  if (!item || !validID(item.request_id) || typeof item.username !== 'string'
    || !/^[a-z0-9][a-z0-9-]{2,31}$/.test(item.username) || typeof item.display_name !== 'string'
    || !['teacher', 'student'].includes(item.role) || !['none', 'starter', 'research','custom'].includes(item.profile)
    || (item.profile==='custom' ? !validTemplateRef(item.template) || !item.services : item.template!==undefined)
    || (item.role === 'teacher' && item.profile !== 'none')
    || !['incomplete', 'waiting', 'linked'].includes(item.stage)
    || (item.stage === 'linked' ? !validID(item.coder_user_id) : item.coder_user_id !== undefined)
    || 'password' in item || 'email' in item) throw invalid()
  if (item.name_revision !== undefined && (item.stage === 'incomplete'
    || !Number.isSafeInteger(item.name_revision) || item.name_revision < 1)) throw invalid()
  if (item.pending_display_name !== undefined && (!item.name_revision
    || typeof item.pending_display_name !== 'string' || !item.pending_display_name.trim()
    || [...item.pending_display_name].length > 64 || item.pending_display_name === item.display_name)) throw invalid()
  if (item.services !== undefined) {
    if (item.role !== 'student') throw invalid()
    return { ...item, services: readOptions(item.services) }
  }
  const { services, ...identity } = item
  return identity
}

export function memberDirectory(raw: unknown): MemberDirectory {
  const data = raw as Schema['MemberDirectory'] | null
  if (!data || typeof data.enabled !== 'boolean' || !Array.isArray(data.items) || !Array.isArray(data.profiles)) throw invalid()
  if (data.profiles.length) studentSetup({stage: 'available', options: data.profiles})
  const items = data.items.map(member)
  if (new Set(items.map(item => item.request_id)).size !== items.length
    || new Set(items.map(item => item.username)).size !== items.length) throw invalid()
  const directory: MemberDirectory = { enabled: data.enabled, profiles: data.profiles, items }
  if (data.services !== undefined) directory.services = readServices(data.services, items)
  return directory
}

export function creationResult(raw: unknown, draft: MemberDraft) {
  const result = member(raw)
  if (result.stage === 'incomplete' || result.request_id !== draft.request_id || result.username !== draft.username
    || !sameTemplate(result.template,draft.template) || !sameOptions(result.services, draft.services) || result.role !== draft.role || result.profile !== draft.profile || result.display_name !== draft.display_name) throw invalid()
  return result
}
