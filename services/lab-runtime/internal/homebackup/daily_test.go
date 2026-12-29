package homebackup

import (
	"context"
	"encoding/json"
	"os"
	"strings"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

const longhornPath = "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/"

func dailyObjects() (ScanTarget, map[string]any) {
	src := collectorObjects()
	target := ScanTarget{PlatformDaily: true, OwnerID: testOwner, Namespace: "coder-u-" + testOwner, Claim: "home-" + strings.ReplaceAll(testOwner, "-", ""), ObservedAt: time.Date(2026, 12, 14, 2, 0, 0, 0, time.UTC)}
	original := "/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + testClaim
	pvc := nestedStringMap(src, original)
	src["/api/v1/namespaces/"+target.Namespace+"/persistentvolumeclaims/"+target.Claim] = pvc
	delete(src, original)
	nestedStringMap(pvc, "metadata")["namespace"] = target.Namespace
	nestedStringMap(pvc, "metadata")["name"] = target.Claim
	nestedStringMap(pvc, "spec")["storageClassName"] = "lab-home-longhorn"
	pv := nestedStringMap(src, "/api/v1/persistentvolumes/"+testPV)
	nestedStringMap(pv, "spec", "claimRef")["namespace"] = target.Namespace
	nestedStringMap(pv, "spec", "claimRef")["name"] = target.Claim
	nestedStringMap(pv, "spec")["storageClassName"] = "lab-home-longhorn"
	pv["status"] = map[string]any{"phase": "Bound"}
	volume := nestedStringMap(src, longhornPath+"volumes/"+testCR)
	volume["spec"] = map[string]any{"backupTargetName": "nas-main", "size": "1000"}
	volume["metadata"].(map[string]any)["labels"] = map[string]any{"recurring-job-group.longhorn.io/coder-home": "enabled"}
	evidence := map[string]any{"namespace": target.Namespace, "pvName": testPV, "pvcName": target.Claim}
	nestedStringMap(volume, "status")["kubernetesStatus"] = evidence
	status, _ := json.Marshal(evidence)
	delete(src, longhornPath+"recurringjobs/"+testJob)
	src[longhornPath+"recurringjobs/"+dailyJob] = map[string]any{
		"metadata": map[string]any{"name": dailyJob}, "spec": map[string]any{"name": dailyJob, "groups": []any{dailyGroup}, "task": "backup-force-create", "cron": "5 18 * * *", "labels": map[string]any{"lab.example/purpose": dailyJob}},
	}
	backup := src[longhornPath+"backups"].([]any)[0].(map[string]any)
	delete(nestedStringMap(backup, "metadata"), "labels")
	for _, k := range []string{"spec", "status"} {
		nestedStringMap(backup, k)["labels"] = map[string]any{"KubernetesStatus": string(status), "RecurringJob": dailyJob, "lab.example/purpose": dailyJob}
		nestedStringMap(backup, k)["snapshotName"] = "snap"
	}
	b := nestedStringMap(backup, "status")
	b["backupTargetName"] = "nas-main"
	b["snapshotCreatedAt"] = "2026-12-13T23:59:59Z"
	b["volumeSize"] = "1000"
	return target, src
}

func readDaily(t *testing.T, input map[string]any, target ScanTarget) (Observation, error) {
	t.Helper()
	client, _ := newFakeKube(t, input, 0)
	rec := &reportRecorder{}
	c := Collector{Reader: client, Reporter: rec}
	obs, err := c.Scan(context.Background(), target)
	if err != nil && rec.count() != 0 {
		t.Fatal("unexpected observation on invalid input")
	}
	return obs, err
}

func TestDailySharedBinding(t *testing.T) {
	target, src := dailyObjects()
	obs, err := readDaily(t, src, target)
	if err != nil || obs.State != StateSuccess || obs.Volume != testPV || obs.RunID != "scheduled:coder-home-daily:backup-a-uid" {
		t.Fatalf("daily observation: %v %s", err, obs.State)
	}
	for _, tc := range []string{"manual", "foreign", "retired", "wrong home", "incomplete", "other target", "missing labels", "different volume", "schedule"} {
		t.Run(tc, func(t *testing.T) {
			target, src := dailyObjects()
			backup := src[longhornPath+"backups"].([]any)[0].(map[string]any)
			status := nestedStringMap(backup, "status")
			switch tc {
			case "manual":
				delete(nestedStringMap(status, "labels"), "RecurringJob")
				delete(nestedStringMap(backup, "spec", "labels"), "RecurringJob")
			case "foreign":
				nestedStringMap(status, "labels")["KubernetesStatus"] = `{"namespace":"coder-u-another","pvName":"pv-home-real"}`
			case "retired":
				nestedStringMap(src, longhornPath+"volumes/"+testCR, "metadata")["deletionTimestamp"] = "retired"
			case "wrong home":
				nestedStringMap(src, "/api/v1/persistentvolumes/"+testPV, "spec", "claimRef")["uid"] = "old"
			case "incomplete":
				status["progress"] = 99
			case "other target":
				status["backupTargetName"] = "other"
			case "missing labels":
				delete(status, "labels")
			case "different volume":
				status["volumeName"] = "foreign"
			case "schedule":
				nestedStringMap(src, longhornPath+"recurringjobs/"+dailyJob, "spec")["task"] = "snapshot"
			}
			obs, err := readDaily(t, src, target)
			if err == nil && obs.State != StateUnknown {
				t.Fatalf("unexpected daily evidence: %s", obs.State)
			}
		})
	}
	target.PlatformDaily = false
	if _, err := readDaily(t, src, target); err == nil {
		t.Fatal("daily schedule used without opt-in")
	}
}

// A read-only Kubernetes sample can also be piped directly to this isolated test
// binary. The expected timestamp is calculated separately by the operations check.
func TestDailyOfflineReadback(t *testing.T) {
	if os.Getenv("LAB_TEST_DAILY_STDIN") != "1" {
		t.Skip("no sample provided")
	}
	var cases []struct {
		Objects  map[string]any
		Target   ScanTarget
		Want     string
		PV       string
		Handle   string
		Replicas []map[string]any
		Manual   []struct {
			ID        string
			Source    time.Time
			Completed time.Time
		}
	}
	if err := json.NewDecoder(os.Stdin).Decode(&cases); err != nil || len(cases) == 0 {
		t.Fatal("invalid offline sample")
	}
	for i, c := range cases {
		obs, err := readDaily(t, c.Objects, c.Target)
		if err != nil || obs.State != StateSuccess || obs.CompletedAt == nil || *obs.CompletedAt != c.Want {
			t.Fatalf("home %d observation mismatch %s %v", i, obs.State, err)
		}
		t.Logf("verified Home %d %s", i, c.Want)
		if c.Handle != "" {
			verifyReplicaReplay(t, i, c.Target, c.Objects, c.Handle, c.Replicas)
		}
		if len(c.Manual) == 0 {
			continue
		}
		client, _ := newFakeKube(t, c.Objects, 0)
		for j, item := range c.Manual {
			job := policy.HomeBackupTask{BackupID: item.ID, OwnerID: c.Target.OwnerID, Claim: c.Target.Claim, Volume: c.PV}
			result, err := AdvanceManual(t.Context(), client, "longhorn-system", job)
			if err != nil || result.Generation != "longhorn/home-backup-"+item.ID ||
				!result.SnapshotAt.Equal(item.Source) || !result.CompletedAt.Equal(item.Completed) {
				t.Fatalf("home %d manual pair %d disagrees: failure=%s transport=%v", i, j, result.Failure, err != nil)
			}
		}
	}
}
