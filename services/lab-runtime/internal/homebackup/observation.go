package homebackup

import (
	"fmt"
	"strings"
	"time"
)

// Observation is the single resolved scheduled-backup snapshot for one trusted
// current binding. Policy receives this once per scan; raw Backup events are
// never sent individually.
type Observation struct {
	OwnerID     string  `json:"owner_id"`
	RunID       string  `json:"run_id"`
	JobName     string  `json:"job_name"`
	PVCUID      string  `json:"pvc_uid"`
	Volume      string  `json:"volume"`
	State       string  `json:"state"`
	ObservedAt  string  `json:"observed_at"`
	CompletedAt *string `json:"completed_at"`
	BackupUID   *string `json:"backup_uid"`
	BackupName  *string `json:"backup_name"`
	ReasonCode  string  `json:"reason_code"`
}

// BuildObservation resolves one scan and enforces the storage/policy contract:
// PV name rather than Longhorn CR name, fixed reason codes, no fabricated run
// ID, no raw error, and no success without completion/backup identity.
func BuildObservation(job Job, volume Volume, backups []Backup, observedAt time.Time) (Observation, error) {
	return buildObservation(job, volume, backups, observedAt, false)
}
func buildObservation(job Job, volume Volume, backups []Backup, observedAt time.Time, daily bool) (Observation, error) {
	if observedAt.IsZero() {
		return Observation{}, fmt.Errorf("observed_at is required")
	}
	if job.Name == "" || job.OwnerID == "" {
		return Observation{}, fmt.Errorf("job name/owner is incomplete")
	}
	expected := JobNameForOwner(job.OwnerID)
	if daily {
		expected = dailyJob
	}
	if job.Name != expected {
		return Observation{}, fmt.Errorf("job name does not match owner")
	}
	if volume.Binding.Namespace == "" || volume.Binding.PVCName == "" || volume.Binding.PVName == "" || volume.Binding.PVCUID == "" || volume.Binding.Volume == "" {
		return Observation{}, fmt.Errorf("current Home binding is incomplete")
	}
	if volume.Binding.Volume != volume.Name {
		return Observation{}, fmt.Errorf("current binding points at another volume")
	}
	out := Observation{
		OwnerID: job.OwnerID, JobName: job.Name, PVCUID: volume.Binding.PVCUID,
		Volume: volume.Binding.PVName, ObservedAt: formatUTC(observedAt),
		ReasonCode: "unknown",
	}
	run := Evaluate(job, volume, backups)
	switch run.Reason {
	case "missing_job_or_volume", "missing_job_owner", "volume_owner_mismatch",
		"volume_not_selected_by_current_group", "current_binding_incomplete",
		"binding_volume_changed":
		return Observation{}, fmt.Errorf("untrusted scheduled backup binding: %s", run.Reason)
	}
	out.State = StateUnknown
	switch run.State {
	case StateSuccess:
		if run.BackupUID == "" || run.BackupName == "" || run.CompletedAt == "" {
			out.ReasonCode = "unknown"
			return out, nil
		}
		completedAt, err := time.Parse(time.RFC3339, run.CompletedAt)
		if err != nil || completedAt.After(observedAt) {
			out.ReasonCode = "unknown"
			return out, nil
		}
		out.State = StateSuccess
		out.ReasonCode = "longhorn_backup_completed"
		out.RunID = "scheduled:" + job.Name + ":" + run.BackupUID
		completed := formatUTC(completedAt)
		uid, name := run.BackupUID, run.BackupName
		out.CompletedAt, out.BackupUID, out.BackupName = &completed, &uid, &name
	case StateFailed:
		out.State = StateFailed
		out.ReasonCode = "longhorn_backup_failed"
		if run.BackupUID != "" {
			out.RunID = "scheduled:" + job.Name + ":" + run.BackupUID
			uid := run.BackupUID
			out.BackupUID = &uid
			if run.BackupName != "" {
				name := run.BackupName
				out.BackupName = &name
			}
		}
	case StateNoNewData:
		out.State = StateNoNewData
		out.ReasonCode = "longhorn_reports_no_new_data"
	default:
		out.State = StateUnknown
		out.ReasonCode = "unknown"
	}
	return out, nil
}

// JobNameForOwner is the Runtime RecurringJob naming rule.
func JobNameForOwner(owner string) string {
	return "lab-home-" + strings.ReplaceAll(owner, "-", "")
}

// formatUTC keeps microsecond precision; RFC3339 formatting would truncate a
// scan at 02:00:00.200 to 02:00:00 and make a valid 02:00:00.100 completion
// look like a future event.
func formatUTC(t time.Time) string {
	return t.UTC().Format("2006-01-02T15:04:05.000000Z")
}
