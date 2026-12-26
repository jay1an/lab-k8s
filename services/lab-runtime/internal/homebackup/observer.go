// Package homebackup associates Longhorn recurring-job runs with one Home
// volume. It is pure parsing: it never infers success/no-new-data from a
// missing backup, a schedule, or lastBackupAt.
package homebackup

import (
	"strings"
	"time"
)

const (
	StateSuccess   = "success"
	StateFailed    = "failed"
	StateNoNewData = "no_new_data"
	StateUnknown   = "unknown"
)

// Binding is the immutable current Home binding, sourced from PVC/PV/Volume.
type Binding struct {
	Namespace string
	PVCName   string
	PVName    string
	PVCUID    string
	Volume    string
}

// Job is the current Longhorn RecurringJob. RunID is derived from the job plus
// the current PVC UID (the owner-specific group); the task name stays stable.
type Job struct {
	Name       string
	OwnerID    string
	Groups     []string
	SpecLabels map[string]string
}

// Volume is the current Longhorn volume CR selected by the job group.
type Volume struct {
	Name    string
	UID     string
	Labels  map[string]string
	Binding Binding
}

// Backup is one Longhorn Backup CR observation.
type Backup struct {
	Name            string
	OwnerID         string
	ObservedAt      string
	UID             string
	SpecLabels      map[string]string
	VolumeName      string
	SnapshotName    string
	State           string
	Error           string
	BackupCreatedAt string
	LastSyncedAt    string
	Progress        int
}

// Run is the result attributed to the current task/binding.
type Run struct {
	JobName      string
	VolumeName   string
	BackupName   string
	BackupUID    string
	State        string
	Reason       string
	CompletedAt  string
	SnapshotName string
}

func backupObservedAt(b Backup) (time.Time, bool) {
	if b.ObservedAt != "" {
		if t, err := time.Parse(time.RFC3339, b.ObservedAt); err == nil {
			return t, true
		}
	}
	return backupTime(b)
}

func backupTime(b Backup) (time.Time, bool) {
	for _, raw := range []string{b.BackupCreatedAt, b.LastSyncedAt} {
		if raw == "" {
			continue
		}
		if t, err := time.Parse(time.RFC3339, raw); err == nil {
			return t, true
		}
	}
	return time.Time{}, false
}

// Collector validation and the final classifier must recognize the same states.
func isCompleted(value string) bool {
	switch strings.ToLower(strings.TrimSpace(value)) {
	case "completed", "complete", "success", "succeeded":
		return true
	default:
		return false
	}
}

// Evaluate selects the newest run for this job and binding, including failures
// and unknown outcomes. A more recent incomplete run must not promote an older
// success. Manual same-volume backups and other owners are excluded.
func Evaluate(job Job, volume Volume, backups []Backup) Run {
	out := Run{JobName: job.Name, VolumeName: volume.Name, State: StateUnknown}
	if job.Name == "" || volume.Name == "" {
		out.Reason = "missing_job_or_volume"
		return out
	}
	if job.OwnerID == "" {
		out.Reason = "missing_job_owner"
		return out
	}
	if owner := volume.Labels["lab.example/owner-id"]; owner != "" && owner != job.OwnerID {
		out.Reason = "volume_owner_mismatch"
		return out
	}
	selected := false
	for _, group := range job.Groups {
		if group == "" {
			continue
		}
		if volume.Labels["recurring-job-group.longhorn.io/"+group] == "enabled" {
			selected = true
			break
		}
	}
	if !selected {
		out.Reason = "volume_not_selected_by_current_group"
		return out
	}
	if volume.Binding.Namespace == "" || volume.Binding.PVCName == "" || volume.Binding.PVName == "" || volume.Binding.PVCUID == "" {
		out.Reason = "current_binding_incomplete"
		return out
	}
	if volume.Binding.Volume == "" || volume.Binding.Volume != volume.Name {
		out.Reason = "binding_volume_changed"
		return out
	}

	// De-duplicate observations of the same Backup UID first. For a single UID,
	// observed_at determines which status observation is newer; sync time is
	// not a run time and is never used for cross-backup ordering.
	latest := map[string]Backup{}
	conflicted := map[string]bool{}
	for i := range backups {
		b := backups[i]
		key := b.UID
		if key == "" {
			key = b.Name
		}
		if key == "" {
			continue
		}
		prior, ok := latest[key]
		if !ok {
			latest[key] = b
			continue
		}
		oldAt, oldOK := backupObservedAt(prior)
		newAt, newOK := backupObservedAt(b)
		switch {
		case newOK && !oldOK:
			latest[key] = b
			delete(conflicted, key)
		case newOK && oldOK && newAt.After(oldAt):
			latest[key] = b
			delete(conflicted, key)
		case newOK && oldOK && newAt.Equal(oldAt) && (prior.State != b.State || prior.Error != b.Error):
			conflicted[key] = true
		}
	}
	valid := make([]Backup, 0, len(latest))
	for key, b := range latest {
		if b.SpecLabels["RecurringJob"] != job.Name && b.SpecLabels["recurringJob"] != job.Name && b.SpecLabels["recurring-job"] != job.Name {
			continue
		}
		if b.VolumeName != volume.Name || b.VolumeName == "" {
			continue
		}
		labelOwner := b.SpecLabels["lab.example/owner-id"]
		if b.OwnerID != "" && labelOwner != "" && b.OwnerID != labelOwner {
			continue
		}
		owner := b.OwnerID
		if owner == "" {
			owner = labelOwner
		}
		if owner == "" || owner != job.OwnerID {
			continue
		}
		if conflicted[key] {
			out.Reason = "conflicting_observations"
			return out
		}
		valid = append(valid, b)
	}
	if len(valid) == 0 {
		out.Reason = "no_recurring_backup_evidence"
		return out
	}
	var candidate *Backup
	if len(valid) == 1 {
		candidate = &valid[0]
	} else {
		times := make([]time.Time, len(valid))
		var newest time.Time
		for i := range valid {
			if valid[i].BackupCreatedAt == "" {
				out.Reason = "ambiguous_run_order"
				return out
			}
			at, err := time.Parse(time.RFC3339, valid[i].BackupCreatedAt)
			if err != nil {
				out.Reason = "invalid_backup_timestamp"
				return out
			}
			times[i] = at
			if at.After(newest) {
				newest = at
			}
		}
		maxIndex, maxCount := -1, 0
		for i, at := range times {
			if at.Equal(newest) {
				maxIndex = i
				maxCount++
			}
		}
		if maxCount != 1 {
			out.Reason = "ambiguous_run_order"
			return out
		}
		candidate = &valid[maxIndex]
	}
	if candidate == nil {
		out.Reason = "no_recurring_backup_evidence"
		return out
	}
	out.BackupName, out.BackupUID = candidate.Name, candidate.UID
	out.SnapshotName = candidate.SnapshotName
	if candidate.Error != "" {
		out.State, out.Reason = StateFailed, candidate.Error
		return out
	}
	state := strings.ToLower(strings.TrimSpace(candidate.State))
	switch {
	case state == "error" || state == "failed" || state == "failure":
		out.State, out.Reason = StateFailed, "longhorn_backup_failed"
	case isCompleted(state):
		if candidate.BackupCreatedAt == "" {
			out.Reason = "success_without_completion_time"
			return out
		}
		if _, err := time.Parse(time.RFC3339, candidate.BackupCreatedAt); err != nil {
			out.Reason = "invalid_backup_timestamp"
			return out
		}
		out.CompletedAt = candidate.BackupCreatedAt
		out.State, out.Reason = StateSuccess, "longhorn_backup_completed"
	case state == "nonewdata" || state == "no-new-data" || state == "no_new_data":
		out.State, out.Reason = StateNoNewData, "longhorn_reports_no_new_data"
	default:
		out.Reason = "backup_state_unknown"
	}
	return out
}
