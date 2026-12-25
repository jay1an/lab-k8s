import { readServices, readOptions, sameOptions, type Services, type StudentOptions } from './studentServices'
import { studentSetup, type StudentProfile, type ProfileKey } from './studentSetup'

export type MemberRole = 'student' | 'teacher'
export type MemberProfile = ProfileKey | 'none'

export interface MemberDraft {
  request_id: string
  username: string
  display_name: string
  role: MemberRole
  profile: MemberProfile
  services?: StudentOptions
}

export interface CreatedMember extends MemberDraft {
  stage: 'incomplete' | 'waiting' | 'linked'
  coder_user_id?: string
  replayed?: boolean
}

export interface MemberDirectory {
  enabled: boolean
  profiles: StudentProfile[]
  items: CreatedMember[]
  services?: Services
}

const validID = (id: unknown) => typeof id === 'string' && /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(id)
const invalid = () => new Error('无法确认账号状态，请刷新。')

function member(raw: unknown): CreatedMember {
  const item = raw as CreatedMember | null
  if (!item || !validID(item.request_id) || typeof item.username !== 'string'
    || !/^[a-z0-9][a-z0-9-]{2,31}$/.test(item.username) || typeof item.display_name !== 'string'
    || !['teacher', 'student'].includes(item.role) || !['none', 'starter', 'research'].includes(item.profile)
    || (item.role === 'teacher' && item.profile !== 'none')
    || !['incomplete', 'waiting', 'linked'].includes(item.stage)
    || (item.stage === 'linked' ? !validID(item.coder_user_id) : item.coder_user_id !== undefined)
    || 'password' in item || 'email' in item) throw invalid()
  if (item.services !== undefined) {
    if (item.role !== 'student') throw invalid()
    return { ...item, services: readOptions(item.services) }
  }
  return item
}

export function memberDirectory(raw: unknown): MemberDirectory {
  const data = raw as MemberDirectory | null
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
    || !sameOptions(result.services, draft.services) || result.role !== draft.role || result.profile !== draft.profile || result.display_name !== draft.display_name) throw invalid()
  return result
}
