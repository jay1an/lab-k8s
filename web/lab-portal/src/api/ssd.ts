import type { components } from './storage-schema'

type Schema = components['schemas']

export type SSDError = Schema['SSDError']
export type SSDSpace = Schema['SSDSpace']
export type SSDTask = Schema['SSDTask']
export type SSDSyncSettings = Schema['SSDSyncSettings']

export type SSDSpaceStatus = SSDSpace['status']
export type SSDTaskStatus = SSDTask['status']
export type SSDSyncTask = SSDTask
export type SSDSyncFrequency = Schema['Frequency']
export type SSDSyncSettingsInput = Schema['ScheduleInput']
