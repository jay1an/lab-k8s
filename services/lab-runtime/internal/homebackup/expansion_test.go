package homebackup

import "testing"

func retainedDay(t *testing.T, name, size, completed string) map[string]any {
	t.Helper()
	_, src := dailyObjects()
	obj := src[longhornPath+"backups"].([]any)[0].(map[string]any)
	obj["metadata"] = map[string]any{"name": name, "uid": name + "-uid"}
	status := nestedStringMap(obj, "status")
	status["snapshotCreatedAt"] = completed
	status["backupCreatedAt"] = completed
	status["volumeSize"] = size
	return obj
}

func TestExpandedVolumeRetainedDays(t *testing.T) {
	const older = "2026-12-12T00:00:00Z"
	const recent = "2026-12-13T00:00:00Z"
	for _, tc := range []struct {
		name             string
		smaller, current string
		expected         string
	}{
		{"retention includes previous capacity", older, recent, StateSuccess},
		{"no full-size backup yet", older, "", StateUnknown},
		{"newer small backup cannot expose older success", recent, older, StateUnknown},
		{"simultaneous evidence is ambiguous", recent, recent, StateUnknown},
	} {
		t.Run(tc.name, func(t *testing.T) {
			target, src := dailyObjects()
			history := []any{retainedDay(t, "small", "100", tc.smaller)}
			if tc.current != "" {
				history = append(history, retainedDay(t, "current", "1000", tc.current))
			}
			for range 2 {
				src[longhornPath+"backups"] = history
				obs, err := readDaily(t, src, target)
				if err != nil || obs.State != tc.expected {
					t.Fatalf("state %s, expected %s (%v)", obs.State, tc.expected, err)
				}
				if tc.expected == StateSuccess {
					if obs.BackupName == nil || *obs.BackupName != "current" || obs.CompletedAt == nil || *obs.CompletedAt != "2026-12-13T00:00:00.000000Z" {
						t.Fatal("reported wrong restore point")
					}
				} else if obs.BackupUID != nil || obs.CompletedAt != nil || obs.RunID != "" {
					t.Fatal("old size supplied completion evidence")
				}
				history[0], history[len(history)-1] = history[len(history)-1], history[0]
			}
		})
	}
}

func TestDailyLatestFailureAfterExpansion(t *testing.T) {
	target, src := dailyObjects()
	failed := retainedDay(t, "failed", "1000", "2026-12-14T00:00:00Z")
	nestedStringMap(failed, "status")["state"] = "Error"
	src[longhornPath+"backups"] = []any{
		retainedDay(t, "old", "100", "2026-12-12T00:00:00Z"), failed,
		retainedDay(t, "current", "1000", "2026-12-13T00:00:00Z"),
	}
	obs, err := readDaily(t, src, target)
	if err != nil || obs.State != StateFailed || obs.RunID != "scheduled:coder-home-daily:failed-uid" || obs.CompletedAt != nil {
		t.Fatalf("latest failure masked: %s %v", obs.State, err)
	}
}

func TestDailyCorruptEvidenceIsNotRetention(t *testing.T) {
	for _, change := range []string{"", "0", "020", "2000", "999999999999999999999", "unbound", "incomplete", "missing-id", "future", "alternate-state"} {
		t.Run(change, func(t *testing.T) {
			target, src := dailyObjects()
			old := retainedDay(t, "old", "100", "2026-12-12T00:00:00Z")
			status := nestedStringMap(old, "status")
			switch change {
			case "unbound":
				nestedStringMap(status, "labels")["KubernetesStatus"] = "{}"
			case "incomplete":
				status["progress"] = 1
			case "missing-id":
				delete(nestedStringMap(old, "metadata"), "uid")
			case "future":
				status["backupCreatedAt"] = "2026-12-14T02:00:01Z"
			case "alternate-state":
				status["state"] = "succeeded"
				status["volumeSize"] = ""
			default:
				status["volumeSize"] = change
			}
			src[longhornPath+"backups"] = append(src[longhornPath+"backups"].([]any), old)
			if _, err := readDaily(t, src, target); err == nil {
				t.Fatal("invalid evidence passed")
			}
		})
	}
}
