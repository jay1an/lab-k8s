package httpapi_test

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
)

func r30ReviewHome(t *testing.T) (*env, uuid.UUID, string) {
	t.Helper()
	e := newEnv(t)
	owner := uuid.New()
	if _, err := e.st.EnsureSubject(context.Background(), owner, "r30-review", ""); err != nil {
		t.Fatal(err)
	}
	volume := "lab-home-" + strings.ReplaceAll(owner.String(), "-", "")
	_, err := e.st.Pool().Exec(context.Background(), `UPDATE homes SET status='READY',enforce='project_quota',project_id=100000,volume_name=$2 WHERE coder_user_id=$1`, owner, volume)
	if err != nil {
		t.Fatal(err)
	}
	return e, owner, volume
}

func TestCoordinatorR30MissingUsageIsNotZero(t *testing.T) {
	for _, explicitNull := range []bool{false, true} {
		t.Run(map[bool]string{false: "missing", true: "null"}[explicitNull], func(t *testing.T) {
			e, owner, volume := r30ReviewHome(t)
			usage := map[string]any{"source": "project_quota", "observed_at": e.now, "project_id": 100000}
			if explicitNull {
				usage["used_bytes"] = nil
			}
			code, _ := e.serviceDo(t, "POST", "/internal/v1/storage/home/observations", storageToken, map[string]any{
				"owner_id": owner, "volume_name": volume, "backend_kind": "nfs", "observed_at": e.now, "usage": usage,
			})
			if code < 400 {
				t.Errorf("missing/null used_bytes accepted as a valid observation: HTTP %d", code)
			}
			obs, err := e.st.GetHomeUsageObservation(context.Background(), owner, volume)
			if err == nil {
				t.Errorf("missing/null used_bytes persisted as %d", obs.UsedBytes)
			}
		})
	}
}

func TestCoordinatorR30RejectedBodyDoesNotWriteLocation(t *testing.T) {
	e, owner, volume := r30ReviewHome(t)
	old := e.now.Add(-time.Minute)
	location := func(path string, at time.Time) map[string]any {
		return map[string]any{
			"kind": "nfs", "observed_at": at, "nodes": []map[string]any{{"name": "storage-node", "disk_path": path}},
		}
	}
	body := map[string]any{"owner_id": owner, "volume_name": volume, "backend_kind": "nfs", "observed_at": old, "location": location("/data/original", old)}
	if code, raw := e.serviceDo(t, "POST", "/internal/v1/storage/home/observations", storageToken, body); code != 200 {
		t.Fatalf("baseline %d %s", code, raw)
	}
	body["observed_at"] = e.now
	body["location"] = location("/data/rejected", e.now)
	body["usage"] = map[string]any{"used_bytes": 123, "source": "project_quota", "observed_at": e.now, "project_id": 999999}
	code, _ := e.serviceDo(t, "POST", "/internal/v1/storage/home/observations", storageToken, body)
	if code != 409 {
		t.Fatalf("wrong project was not rejected: %d", code)
	}
	loc, err := e.st.GetHomeStorageLocation(context.Background(), owner, volume)
	if err != nil {
		t.Fatal(err)
	}
	if loc.Nodes[0].DiskPath != "/data/original" || !loc.ObservedAt.Equal(old) {
		t.Fatalf("HTTP 409 still changed persisted location: %+v", loc)
	}
}
