package homebackup

import (
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"
)

func TestBuildObservationSuccessUsesPVAndFixedReason(t *testing.T) {
	job, vol := base()
	vol.Binding.PVName = "pv-home-real"
	vol.Name = "vol-cr-short"
	vol.Binding.Volume = vol.Name
	vol.Labels["recurring-job-group.longhorn.io/lab-home-11111111111141118111111111111111-pvc1"] = "enabled"
	b := backup("backup-a", "Completed")
	b.UID = "uid-a"
	b.VolumeName = vol.Name
	at := mustTime(t, "2026-12-14T02:00:00Z")
	obs, err := BuildObservation(job, vol, []Backup{b}, at)
	if err != nil {
		t.Fatal(err)
	}
	if obs.Volume != "pv-home-real" || obs.PVCUID != "pvc-1" || obs.RunID != "scheduled:lab-home-11111111111141118111111111111111:uid-a" {
		t.Fatalf("identity: %+v", obs)
	}
	if obs.ReasonCode != "longhorn_backup_completed" || obs.CompletedAt == nil || *obs.CompletedAt != "2026-12-14T00:00:00.000000Z" {
		t.Fatalf("success: %+v", obs)
	}
	raw, _ := json.Marshal(obs)
	if strings.Contains(string(raw), "vol-cr-short") {
		t.Fatalf("CR name leaked: %s", raw)
	}
}

func TestBuildObservationFailureDoesNotLeakRawError(t *testing.T) {
	job, vol := base()
	b := backup("backup-b", "Error")
	b.Error = "target secret path /mnt/nas/private failed"
	obs, err := BuildObservation(job, vol, []Backup{b}, mustTime(t, "2026-12-14T02:00:00Z"))
	if err != nil {
		t.Fatal(err)
	}
	if obs.State != StateFailed || obs.ReasonCode != "longhorn_backup_failed" {
		t.Fatalf("failure: %+v", obs)
	}
	raw, _ := json.Marshal(obs)
	if strings.Contains(string(raw), "secret") || strings.Contains(string(raw), "private") {
		t.Fatalf("raw error leaked: %s", raw)
	}
}

func TestBuildObservationNoNewDataAndUnknownHaveNoRunIdentity(t *testing.T) {
	job, vol := base()
	for _, state := range []string{"NoNewData", "Skipped", "Unknown"} {
		b := backup("b", state)
		obs, err := BuildObservation(job, vol, []Backup{b}, mustTime(t, "2026-12-14T02:00:00Z"))
		if err != nil {
			t.Fatal(err)
		}
		want := StateUnknown
		if state == "NoNewData" {
			want = StateNoNewData
		}
		if obs.State != want {
			t.Fatalf("%s state=%s", state, obs.State)
		}
		if obs.RunID != "" || obs.BackupUID != nil || obs.BackupName != nil || obs.CompletedAt != nil {
			t.Fatalf("%s fabricated identity: %+v", state, obs)
		}
	}
}

func TestBuildObservationSameScanAmbiguityAndSuccessWithoutIdentity(t *testing.T) {
	job, vol := base()
	old := backup("old", "Completed")
	old.BackupCreatedAt = "2026-12-14T00:00:00Z"
	failed := backup("failed", "Error")
	failed.Error = "x"
	failed.BackupCreatedAt = ""
	obs, err := BuildObservation(job, vol, []Backup{old, failed}, mustTime(t, "2026-12-14T02:00:00Z"))
	if err != nil {
		t.Fatal(err)
	}
	if obs.State != StateUnknown || obs.RunID != "" || obs.CompletedAt != nil {
		t.Fatalf("ambiguous scan: %+v", obs)
	}
	missing := backup("missing", "Completed")
	missing.UID = ""
	missing.Name = ""
	if obs, err = BuildObservation(job, vol, []Backup{missing}, mustTime(t, "2026-12-14T02:00:00Z")); err != nil {
		t.Fatal(err)
	}
	if obs.State != StateUnknown || obs.BackupUID != nil || obs.BackupName != nil {
		t.Fatalf("success without identity: %+v", obs)
	}
}

func TestBuildObservationRejectsUntrustedBinding(t *testing.T) {
	job, vol := base()
	vol.Binding.PVCUID = ""
	if _, err := BuildObservation(job, vol, nil, mustTime(t, "2026-12-14T02:00:00Z")); err == nil {
		t.Fatal("missing PVC UID accepted")
	}
	job.OwnerID = ""
	if _, err := BuildObservation(job, baseVol(), nil, mustTime(t, "2026-12-14T02:00:00Z")); err == nil {
		t.Fatal("missing owner accepted")
	}
}

func baseVol() Volume { _, v := base(); return v }
func mustTime(t *testing.T, s string) time.Time {
	t.Helper()
	v, err := time.Parse(time.RFC3339, s)
	if err != nil {
		t.Fatal(err)
	}
	return v
}

func TestSnapshotSamplesMatchContract(t *testing.T) {
	for _, file := range []string{"testdata/snapshot-success.json", "testdata/snapshot-unknown.json"} {
		raw, err := os.ReadFile(file)
		if err != nil {
			t.Fatal(err)
		}
		var obs Observation
		if err := json.Unmarshal(raw, &obs); err != nil {
			t.Fatal(err)
		}
		if obs.OwnerID == "" || obs.JobName == "" || obs.PVCUID == "" || obs.Volume == "" || obs.ObservedAt == "" {
			t.Fatalf("incomplete sample %s: %+v", file, obs)
		}
	}
}

func TestBuildObservationFractionalPrecisionAndFutureCompletion(t *testing.T) {
	job, vol := base()
	// Completion 02:00:00.100, scan 02:00:00.200: must remain a valid success.
	b := backup("precise", "Completed")
	b.BackupCreatedAt = "2026-12-14T02:00:00.100000Z"
	obs, err := BuildObservation(job, vol, []Backup{b}, mustTimeNano(t, "2026-12-14T02:00:00.200000Z"))
	if err != nil {
		t.Fatal(err)
	}
	if obs.State != StateSuccess {
		t.Fatalf("fractional success: %+v", obs)
	}
	if obs.ObservedAt != "2026-12-14T02:00:00.200000Z" {
		t.Fatalf("scan precision lost: %s", obs.ObservedAt)
	}
	b.BackupCreatedAt = "2026-12-14T02:00:00.300000Z"
	if obs, err = BuildObservation(job, vol, []Backup{b}, mustTimeNano(t, "2026-12-14T02:00:00.200000Z")); err != nil {
		t.Fatal(err)
	}
	if obs.State != StateUnknown || obs.CompletedAt != nil {
		t.Fatalf("future completion became success: %+v", obs)
	}
}

func TestBuildObservationRejectsWrongTaskNameAndGroup(t *testing.T) {
	job, vol := base()
	job.Name = "lab-home-other"
	if _, err := BuildObservation(job, vol, nil, mustTime(t, "2026-12-14T02:00:00Z")); err == nil {
		t.Fatal("wrong job name accepted")
	}
	job, vol = base()
	vol.Labels = map[string]string{"recurring-job-group.longhorn.io/other": "enabled"}
	if _, err := BuildObservation(job, vol, nil, mustTime(t, "2026-12-14T02:00:00Z")); err == nil {
		t.Fatal("unselected group accepted")
	}
}

func mustTimeNano(t *testing.T, s string) time.Time {
	t.Helper()
	v, err := time.Parse(time.RFC3339Nano, s)
	if err != nil {
		t.Fatal(err)
	}
	return v
}
