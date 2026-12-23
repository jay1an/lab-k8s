package homebackup

import (
	"context"
	"errors"
	"testing"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

func TestManagedHomeUsesOnlyConfirmedDailyReceipts(t *testing.T) {
	for _, mode := range []string{"managed", "before-first", "not-enrolled", "not-ready", "off", "daily-off", "invalid"} {
		t.Run(mode, func(t *testing.T) {
			target, objects := dailyObjects()
			if mode == "before-first" {
				objects[longhornPath+"backups"] = []any{}
			}
			client, _ := newFakeKube(t, objects, 0)
			rec := &reportRecorder{}
			uid, quota := int64(200001), int64(20)<<30
			u := policy.User{UserID: target.OwnerID, Namespace: target.Namespace,
				ManagedStudent: mode != "not-enrolled", Quota: policy.QuotaProjection{HomeStorageBytes: quota},
				Home: policy.HomeProjection{Ready: mode != "not-ready", Initialized: true, Namespace: target.Namespace,
					Claim: target.Claim, BackendKind: "longhorn", StorageClass: "lab-home-longhorn", Volume: testPV,
					CSIDriver: "driver.longhorn.io", RequestedBytes: &quota, UID: &uid, GID: &uid}}
			if mode == "invalid" {
				u.Home.Claim = "another"
			}
			var problems []error
			loop := Loop{ObserveDaily: mode != "daily-off", ManagedStudents: mode != "off",
				Source:  &fakeSource{state: stateWith(u, u)},
				Scanner: &Collector{Reader: client, Reporter: rec}, OnError: func(err error) { problems = append(problems, err) }}
			loop.scan(context.Background(), map[string]bool{"existing": true}, func() time.Time { return target.ObservedAt })
			if mode == "invalid" {
				if len(problems) == 0 || rec.count() != 0 {
					t.Fatal("invalid enrollment reported")
				}
				return
			}
			if len(problems) > 0 {
				t.Fatal(problems)
			}
			if mode != "managed" && mode != "before-first" {
				if rec.count() != 0 {
					t.Fatal("not in managed scope")
				}
				return
			}
			if rec.count() != 1 {
				t.Fatalf("got %d results", rec.count())
			}
			result := rec.items[0]
			if result.JobName != dailyJob || (result.State == StateSuccess) != (mode == "managed") {
				t.Fatalf("bad report %+v", result)
			}
		})
	}
}

type countingReader struct {
	KubeReader
	listings int
	fail     bool
}

func (r *countingReader) ListObjectsPresent(ctx context.Context, resource kube.Resource, ns, selector string) ([]map[string]any, bool, error) {
	r.listings++
	if r.fail {
		return nil, false, errors.New("unavailable")
	}
	return r.KubeReader.ListObjectsPresent(ctx, resource, ns, selector)
}

func TestOneBackupListingPerRoundAndRetry(t *testing.T) {
	target, objects := dailyObjects()
	client, _ := newFakeKube(t, objects, 0)
	reader := &countingReader{KubeReader: client}
	rec := &reportRecorder{}
	collector := Collector{Reader: reader, Reporter: rec}
	ctx := context.Background()
	for i := 1; i <= 3; i++ {
		reader.fail = i == 2
		round := collector.startRound(ctx)
		for j := 0; j < 3; j++ {
			result, err := round.Scan(ctx, target)
			if (err != nil) != reader.fail || (!reader.fail && result.State != StateSuccess) {
				t.Fatalf("round %d, %v: %+v", i, err, result)
			}
		}
		if reader.listings != i {
			t.Fatalf("round %d made %d total listings", i, reader.listings)
		}
	}
	if rec.count() != 6 {
		t.Fatal("failed listing must not overwrite a trusted report")
	}
}
