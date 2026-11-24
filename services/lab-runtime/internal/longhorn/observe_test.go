package longhorn

import "testing"

func TestParseBackupsUsesStandardStatus(t *testing.T) {
	items := []map[string]any{
		{"metadata": map[string]any{"name": "backup-1"},
			"spec": map[string]any{"volumeName": "home-a"},
			"status": map[string]any{"state": "Completed", "progress": float64(100),
				"lastSyncedAt": "2026-11-24T00:00:00Z"}},
	}
	got := ParseBackups(items)
	if len(got) != 1 || got[0].VolumeName != "home-a" || got[0].State != "Completed" ||
		got[0].Progress != 100 || got[0].LastSyncedAt.IsZero() {
		t.Fatalf("parsed backup = %+v", got)
	}
}
