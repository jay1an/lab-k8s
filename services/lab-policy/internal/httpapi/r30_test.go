package httpapi_test

import (
	"context"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR30NFSHomeObservationAndLocation(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	admin, owner := uuid.New(), uuid.New()
	at := e.login(t, coder.User{ID: admin, Username: "r30-admin", Status: "active"})
	ot := e.login(t, coder.User{ID: owner, Username: "r30-owner", Status: "active"})
	for _, u := range []uuid.UUID{admin, owner} {
		if _, err := e.st.EnsureSubject(ctx, u, "r30-"+u.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
	}
	if err := e.st.BootstrapAdmin(ctx, admin, "r30-admin"); err != nil {
		t.Fatal(err)
	}
	vol := "lab-home-" + strings.ReplaceAll(owner.String(), "-", "")
	project := 100000
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY', hard_limit_bytes=107374182400,
		enforce='project_quota', project_id=$2, volume_name=$3 WHERE coder_user_id=$1`, owner, project, vol); err != nil {
		t.Fatal(err)
	}
	// No workspace is created; observation still applies.
	obsAt := e.now.Add(-time.Minute)
	code, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/observations", storageToken, map[string]any{
		"owner_id": owner, "volume_name": vol, "backend_kind": "nfs", "observed_at": obsAt,
		"usage": map[string]any{"used_bytes": 0, "source": "project_quota", "observed_at": obsAt, "project_id": project},
		"location": map[string]any{"kind": "nfs", "observed_at": obsAt,
			"nodes": []map[string]any{{"name": "lab-control-01", "disk_path": "/data/lab-storage-platform/users/" + strings.ReplaceAll(owner.String(), "-", "")}}},
	})
	if code != 200 {
		t.Fatalf("observation: %d %s", code, body)
	}
	for _, tok := range []string{ot, at} {
		path := "/api/v2/lab/platform/me/home"
		if tok == at {
			path = "/api/v2/lab/platform/admin/users/" + owner.String()
		}
		code, body = e.userDo(t, "GET", path, tok, nil)
		if code != 200 || !strings.Contains(string(body), `"storage_location":{"status":"fresh","kind":"nfs"`) ||
			!strings.Contains(string(body), `"disk_path":"/data/lab-storage-platform/users/`) ||
			!strings.Contains(string(body), `"used_bytes":0`) || !strings.Contains(string(body), `"usage_status":"fresh"`) ||
			!strings.Contains(string(body), `"usage_source":"project_quota"`) {
			t.Fatalf("home view %s: %d %s", path, code, body)
		}
	}
	// Wrong project/volume are rejected; no overwrite.
	code, _ = e.serviceDo(t, "POST", "/internal/v1/storage/home/observations", storageToken, map[string]any{
		"owner_id": owner, "volume_name": vol, "backend_kind": "nfs", "observed_at": e.now,
		"usage": map[string]any{"used_bytes": 99, "source": "project_quota", "observed_at": e.now, "project_id": project + 1},
	})
	if code != 409 {
		t.Fatalf("wrong project = %d", code)
	}
	code, _ = e.serviceDo(t, "POST", "/internal/v1/storage/home/observations", storageToken, map[string]any{
		"owner_id": owner, "volume_name": "pvc-other", "backend_kind": "nfs", "observed_at": e.now,
		"usage": map[string]any{"used_bytes": 99, "source": "project_quota", "observed_at": e.now, "project_id": project},
	})
	if code != 409 {
		t.Fatalf("wrong volume = %d", code)
	}
	// Stale retains the original sample time.
	if _, err := e.st.Pool().Exec(ctx, `UPDATE home_usage_observations SET observed_at=$2 WHERE owner_id=$1`, owner, e.now.Add(-5*time.Minute)); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE home_storage_locations SET observed_at=$2 WHERE owner_id=$1`, owner, e.now.Add(-5*time.Minute)); err != nil {
		t.Fatal(err)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/me/home", ot, nil)
	if code != 200 || !strings.Contains(string(body), `"storage_location":{"status":"stale"`) || !strings.Contains(string(body), `"usage_status":"stale"`) {
		t.Fatalf("stale: %d %s", code, body)
	}
}
