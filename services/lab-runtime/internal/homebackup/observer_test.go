package homebackup

import (
	"strings"
	"testing"
)

func base() (Job, Volume) {
	owner := "11111111-1111-4111-8111-111111111111"
	job := Job{Name: "lab-home-" + strings.ReplaceAll(owner, "-", ""), OwnerID: owner, Groups: []string{"lab-home-abc-pvc1"}}
	vol := Volume{Name: "vol-current", UID: "vol-current-uid",
		Labels:  map[string]string{"recurring-job-group.longhorn.io/lab-home-abc-pvc1": "enabled"},
		Binding: Binding{Namespace: "coder-u-a", PVCName: "home-a", PVName: "pv-a", PVCUID: "pvc-1", Volume: "vol-current"}}
	return job, vol
}

func backup(name, state string) Backup {
	return Backup{Name: name, UID: name + "-uid", OwnerID: "11111111-1111-4111-8111-111111111111",
		SpecLabels: map[string]string{"RecurringJob": "lab-home-11111111111141118111111111111111"},
		VolumeName: "vol-current", State: state, BackupCreatedAt: "2026-12-14T00:00:00Z"}
}

func TestStates(t *testing.T) {
	job, vol := base()
	for state, want := range map[string]string{"Completed": StateSuccess, "Error": StateFailed, "NoNewData": StateNoNewData, "Unknown": StateUnknown} {
		r := Evaluate(job, vol, []Backup{backup("b-"+state, state)})
		if r.State != want {
			t.Fatalf("%s => %+v want %s", state, r, want)
		}
	}
}

func TestManualOtherOwnerOldDiskAndMissingEvidenceAreUnknown(t *testing.T) {
	job, vol := base()
	manual := backup("manual", "Completed")
	manual.SpecLabels = map[string]string{}
	other := backup("other", "Completed")
	other.SpecLabels["RecurringJob"] = "other-job"
	old := backup("old", "Completed")
	old.VolumeName = "vol-old"
	for name, b := range map[string]Backup{"manual": manual, "other": other, "old": old} {
		r := Evaluate(job, vol, []Backup{b})
		if r.State != StateUnknown {
			t.Fatalf("%s must not be attributed: %+v", name, r)
		}
	}
	if r := Evaluate(job, vol, nil); r.State != StateUnknown {
		t.Fatalf("missing evidence inferred success: %+v", r)
	}
	// A schedule/lastBackupAt alone is not passed as evidence; no synthetic inference.
}

func TestDuplicateObservationAndLatestOnly(t *testing.T) {
	job, vol := base()
	b := backup("b", "Completed")
	r := Evaluate(job, vol, []Backup{b, b})
	if r.State != StateSuccess || r.BackupName != "b" {
		t.Fatalf("duplicate: %+v", r)
	}
}

func TestWrongGroupOrIncompleteBindingUnknown(t *testing.T) {
	job, vol := base()
	vol.Labels = map[string]string{"recurring-job-group.longhorn.io/other": "enabled"}
	if r := Evaluate(job, vol, []Backup{backup("b", "Completed")}); r.State != StateUnknown {
		t.Fatalf("wrong group: %+v", r)
	}
	job, vol = base()
	vol.Binding.PVCName = ""
	if r := Evaluate(job, vol, []Backup{backup("b", "Completed")}); r.State != StateUnknown {
		t.Fatalf("incomplete binding: %+v", r)
	}
}

func TestLatestRunAndFailureEvidence(t *testing.T) {
	job, vol := base()
	older := backup("older", "Completed")
	older.BackupCreatedAt = "2026-12-13T00:00:00Z"
	newer := backup("newer", "Error")
	newer.Error = "backup target unavailable"
	newer.BackupCreatedAt = "2026-12-14T00:00:00Z"
	r := Evaluate(job, vol, []Backup{newer, older})
	if r.State != StateFailed || r.BackupName != "newer" {
		t.Fatalf("latest failure not selected: %+v", r)
	}
	missing := backup("missing-time", "Completed")
	missing.BackupCreatedAt = ""
	if got := Evaluate(job, vol, []Backup{missing}); got.State != StateUnknown {
		t.Fatalf("success without time: %+v", got)
	}
}

func TestIncompleteBindingsAndOwnersAreUnknown(t *testing.T) {
	cases := map[string]func(*Job, *Volume, *Backup){
		"missing-pvc-uid":    func(j *Job, v *Volume, b *Backup) { v.Binding.PVCUID = "" },
		"old-volume-binding": func(j *Job, v *Volume, b *Backup) { v.Binding.Volume = "old-volume" },
		"missing-job-owner":  func(j *Job, v *Volume, b *Backup) { j.OwnerID = "" },
		"wrong-backup-owner": func(j *Job, v *Volume, b *Backup) { b.OwnerID = "other-owner" },
		"missing-backup-owner": func(j *Job, v *Volume, b *Backup) {
			b.OwnerID = ""
			b.SpecLabels = map[string]string{"RecurringJob": "lab-home-abc"}
		},
		"skipped":          func(j *Job, v *Volume, b *Backup) { b.State = "Skipped" },
		"last-synced-only": func(j *Job, v *Volume, b *Backup) { b.BackupCreatedAt = ""; b.LastSyncedAt = "2026-12-14T00:00:00Z" },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			j, v := base()
			b := backup("b", "Completed")
			mutate(&j, &v, &b)
			if got := Evaluate(j, v, []Backup{b}); got.State != StateUnknown {
				t.Fatalf("%s => %+v", name, got)
			}
		})
	}
}

func TestSameUIDOutOfOrderUsesLatestObservation(t *testing.T) {
	job, vol := base()
	ok := backup("same", "Completed")
	ok.ObservedAt = "2026-12-14T00:00:00Z"
	bad := backup("same", "Error")
	bad.Error = "upload failed"
	bad.ObservedAt = "2026-12-14T00:01:00Z"
	if got := Evaluate(job, vol, []Backup{bad, ok}); got.State != StateFailed {
		t.Fatalf("latest state not selected: %+v", got)
	}
	ok.ObservedAt = "2026-12-14T00:02:00Z"
	if got := Evaluate(job, vol, []Backup{bad, ok}); got.State != StateSuccess {
		t.Fatalf("latest success not selected: %+v", got)
	}
}

func TestR45RunOrderingAcrossBackupIDs(t *testing.T) {
	job, vol := base()
	old := backup("old", "Completed")
	old.BackupCreatedAt = "2026-12-14T00:00:00Z"
	newer := backup("newer", "Completed")
	newer.BackupCreatedAt = "2026-12-14T01:00:00Z"
	if got := Evaluate(job, vol, []Backup{newer, old}); got.State != StateSuccess || got.BackupName != "newer" {
		t.Fatalf("latest success: %+v", got)
	}
	failed := backup("failed", "Error")
	failed.Error = "upload failed"
	failed.BackupCreatedAt = "2026-12-13T00:00:00Z"
	if got := Evaluate(job, vol, []Backup{failed, newer}); got.State != StateSuccess || got.BackupName != "newer" {
		t.Fatalf("recovery: %+v", got)
	}
	// Two distinct IDs at the same completion instant cannot identify the latest.
	tie := backup("tie", "Error")
	tie.Error = "x"
	tie.BackupCreatedAt = newer.BackupCreatedAt
	if got := Evaluate(job, vol, []Backup{newer, tie}); got.State == StateSuccess {
		t.Fatalf("tie reported success: %+v", got)
	}
}

func TestR45SupersededOldConflictDoesNotHideUniqueLatest(t *testing.T) {
	job, vol := base()
	old := backup("old", "Completed")
	old.BackupCreatedAt = "2026-12-14T00:00:00Z"
	failed := backup("failed", "Error")
	failed.Error = "x"
	failed.BackupCreatedAt = "2026-12-14T00:00:00Z"
	current := backup("current", "Completed")
	current.BackupCreatedAt = "2026-12-14T01:00:00Z"
	for i := 0; i < 16; i++ {
		records := [][]Backup{{old, failed, current}, {current, failed, old}}[i%2]
		got := Evaluate(job, vol, records)
		if got.State != StateSuccess || got.BackupUID != current.UID {
			t.Fatalf("latest unique not chosen: %+v", got)
		}
	}
	// Same UID: a newer unique observation supersedes an older conflict.
	a, b, c := old, failed, current
	a.UID, b.UID, c.UID = "same", "same", "same"
	a.Name, b.Name, c.Name = "same", "same", "same"
	a.ObservedAt, b.ObservedAt = "2026-12-14T00:00:00Z", "2026-12-14T00:00:00Z"
	c.ObservedAt = "2026-12-14T01:00:00Z"
	if got := Evaluate(job, vol, []Backup{a, b, c}); got.State != StateSuccess {
		t.Fatalf("newer observation did not clear conflict: %+v", got)
	}
	// An unrelated manual conflict must not poison the scheduled result.
	a, b = old, failed
	a.SpecLabels, b.SpecLabels = nil, nil
	a.UID, b.UID = "manual", "manual"
	a.Name, b.Name = "manual", "manual"
	if got := Evaluate(job, vol, []Backup{a, b, current}); got.State != StateSuccess {
		t.Fatalf("manual conflict poisoned result: %+v", got)
	}
}
