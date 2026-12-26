import type { components } from './storage-schema'

type Schema = components['schemas']

export type HomeBackupTask = Schema['HomeBackupTask']
export type HomeScheduledBackup = Schema['HomeScheduledBackup']
export type HomeBackupSettings = Schema['HomeBackupSettings']
export type HomeBackupStatus = Schema['HomeBackupStatus']

export type HomeBackupFrequency = Schema['Frequency']
export type HomeBackupState = HomeBackupTask['status']
export type HomeScheduledState = HomeScheduledBackup['state']
export type HomeBackupSettingsInput = Schema['ScheduleInput']
