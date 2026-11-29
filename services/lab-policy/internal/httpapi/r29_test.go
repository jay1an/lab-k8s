package httpapi_test

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/store"
)

func TestR29AdminHomeDiskUsageUsesTargetUserVolume(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	admin, a, b, c := uuid.New(), uuid.New(), uuid.New(), uuid.New()
	at := e.login(t, coder.User{ID: admin, Username: "r29-admin", Status: "active"})
	ta := e.login(t, coder.User{ID: a, Username: "r29-a", Status: "active"})
	tb := e.login(t, coder.User{ID: b, Username: "r29-b", Status: "active"})
	_ = tb
	for _, u := range []uuid.UUID{admin, a, b, c} {
		if _, err := e.st.EnsureSubject(ctx, u, "r29-"+u.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
	}
	if err := e.st.BootstrapAdmin(ctx, admin, "r29-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY', hard_limit_bytes=1073741824, volume_name='pvc-a' WHERE coder_user_id=$1`, a); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY', hard_limit_bytes=1073741824, volume_name='pvc-b' WHERE coder_user_id=$1`, b); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY', hard_limit_bytes=1073741824, volume_name='pvc-c-new' WHERE coder_user_id=$1`, c); err != nil {
		t.Fatal(err)
	}
	mk := func(o uuid.UUID, vol string, used int64, at time.Time) {
		if err := e.st.SaveHomeDiskObservation(ctx, store.HomeDiskObservation{OwnerID: o, VolumeName: vol,
			TotalBytes: 1000, UsedBytes: used, AvailableBytes: 1000 - used, ObservedAt: at, Source: "coder_agent"}, e.now); err != nil {
			t.Fatal(err)
		}
	}
	mk(a, "pvc-a", 100, e.now.Add(-time.Minute))
	mk(b, "pvc-b", 200, e.now.Add(-time.Minute))
	mk(c, "pvc-c-old", 300, e.now.Add(-time.Minute)) // replaced volume must not be reused
	var adminResp struct {
		Home struct {
			DiskUsage *struct {
				Status         string `json:"status"`
				TotalBytes     *int64 `json:"total_bytes"`
				UsedBytes      *int64 `json:"used_bytes"`
				AvailableBytes *int64 `json:"available_bytes"`
			} `json:"disk_usage"`
		} `json:"home"`
	}
	code, body := e.userDo(t, "GET", "/api/v2/lab/platform/admin/users/"+a.String(), at, nil)
	if code != 200 {
		t.Fatalf("admin A: %d %s", code, body)
	}
	if err := json.Unmarshal(body, &adminResp); err != nil {
		t.Fatal(err)
	}
	if adminResp.Home.DiskUsage == nil || adminResp.Home.DiskUsage.Status != "fresh" || adminResp.Home.DiskUsage.UsedBytes == nil || *adminResp.Home.DiskUsage.UsedBytes != 100 {
		t.Fatalf("admin A disk usage: %s", body)
	}
	code, memberBody := e.userDo(t, "GET", "/api/v2/lab/platform/me/home", ta, nil)
	if code != 200 || !containsJSON(memberBody, `"status":"fresh"`) || !containsJSON(memberBody, `"used_bytes":100`) {
		t.Fatalf("member A disk usage: %d %s", code, memberBody)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/admin/users/"+b.String(), at, nil)
	if code != 200 {
		t.Fatalf("admin B: %d %s", code, body)
	}
	if err := json.Unmarshal(body, &adminResp); err != nil {
		t.Fatal(err)
	}
	if adminResp.Home.DiskUsage == nil || adminResp.Home.DiskUsage.UsedBytes == nil || *adminResp.Home.DiskUsage.UsedBytes != 200 {
		t.Fatalf("admin B disk usage: %s", body)
	}
	// Member cannot read another user's admin detail.
	if code, _ := e.userDo(t, "GET", "/api/v2/lab/platform/admin/users/"+b.String(), ta, nil); code != 403 {
		t.Fatalf("member admin detail = %d", code)
	}
	// Stale cache remains visible with original time.
	if _, err := e.st.Pool().Exec(ctx, `UPDATE home_disk_observations SET observed_at=$3 WHERE owner_id=$1 AND volume_name=$2`, a, "pvc-a", e.now.Add(-5*time.Minute)); err != nil {
		t.Fatal(err)
	}
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/admin/users/"+a.String(), at, nil)
	if code != 200 || !containsJSON(body, `"status":"stale"`) || !containsJSON(body, `"observed_at":"2026-11-13T11:55:00Z"`) {
		t.Fatalf("admin stale: %d %s", code, body)
	}
	// Changed volume: old observation must not be reused; no new observation -> unavailable/null.
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/admin/users/"+c.String(), at, nil)
	if code != 200 || !containsJSON(body, `"status":"unavailable"`) || !containsJSON(body, `"used_bytes":null`) {
		t.Fatalf("changed volume: %d %s", code, body)
	}
}

func containsJSON(b []byte, s string) bool { return stringContains(string(b), s) }

func stringContains(s, sub string) bool { return strings.Contains(s, sub) }
