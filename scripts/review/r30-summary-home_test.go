package httpapi_test

import (
	"context"
	"encoding/json"
	"reflect"
	"testing"
	"time"

	"lab.internal/lab-policy/internal/coder"
)

func TestCoordinatorR30PortalSummaryUsesObservedHome(t *testing.T) {
	e, owner, volume := r30ReviewHome(t)
	token := e.login(t, coder.User{ID: owner, Username: "r30-summary", Status: "active"})
	at := e.now.Add(-time.Minute)
	code, raw := e.serviceDo(t, "POST", "/internal/v1/storage/home/observations", storageToken, map[string]any{
		"owner_id": owner, "volume_name": volume, "backend_kind": "nfs", "observed_at": at,
		"usage":    map[string]any{"used_bytes": 4096, "project_id": 100000, "source": "project_quota", "observed_at": at},
		"location": map[string]any{"kind": "nfs", "observed_at": at, "nodes": []map[string]any{{"name": "storage-node", "disk_path": "/data"}}},
	})
	if code != 200 {
		t.Fatalf("seed observation: %d %s", code, raw)
	}
	check := func(wantStatus string) {
		t.Helper()
		code, raw := e.userDo(t, "GET", "/api/v2/lab/platform/me", token, nil)
		if code != 200 {
			t.Fatalf("summary %d %s", code, raw)
		}
		var me map[string]any
		if err := json.Unmarshal(raw, &me); err != nil {
			t.Fatal(err)
		}
		if me["csrf_token"] == nil {
			t.Fatal("session CSRF field disappeared")
		}
		summary := me["home"].(map[string]any)
		code, raw = e.userDo(t, "GET", "/api/v2/lab/platform/me/home", token, nil)
		if code != 200 {
			t.Fatalf("full Home %d %s", code, raw)
		}
		var full map[string]any
		if err := json.Unmarshal(raw, &full); err != nil {
			t.Fatal(err)
		}
		for _, key := range []string{"storage_location", "quota", "disk_usage"} {
			if !reflect.DeepEqual(summary[key], full[key]) {
				t.Errorf("portal /me.home %s differs from /me/home: summary=%v full=%v", key, summary[key], full[key])
			}
		}
		q := summary["quota"].(map[string]any)
		if q["used_bytes"] != float64(4096) || q["usage_status"] != wantStatus {
			t.Errorf("portal summary does not expose observed quota: %v", q)
		}
	}
	check("fresh")
	for _, table := range []string{"home_usage_observations", "home_storage_locations"} {
		if _, err := e.st.Pool().Exec(context.Background(), "UPDATE "+table+" SET observed_at=$2 WHERE owner_id=$1", owner, e.now.Add(-5*time.Minute)); err != nil {
			t.Fatal(err)
		}
	}
	check("stale")
}
