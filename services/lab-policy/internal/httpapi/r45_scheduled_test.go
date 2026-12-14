package httpapi_test

import (
	"context"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR45ScheduledBackupHTTP(t *testing.T) {
	e := newEnv(t)
	member := uuid.New()
	if _, err := e.st.EnsureSubject(context.Background(), member, "r45http", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, member)
	volume, pvc := "pv-r45http", "pvc-r45http"
	if _, err := e.st.Pool().Exec(context.Background(), `UPDATE homes SET status='READY',volume_name=$2,init_pvc_uid=$3 WHERE coder_user_id=$1`, member, volume, pvc); err != nil {
		t.Fatal(err)
	}
	job := "lab-home-" + strings.ReplaceAll(member.String(), "-", "")
	now := e.now.UTC()
	obs := map[string]any{"owner_id": member, "run_id": "scheduled:" + job + ":b1", "job_name": job,
		"pvc_uid": pvc, "volume": volume, "state": "success", "reason_code": "longhorn_backup_completed",
		"observed_at": now.Format(time.RFC3339), "completed_at": now.Add(-time.Minute).Format(time.RFC3339),
		"backup_uid": "b1", "backup_name": "backup-b1"}
	code, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/observations", storageToken, obs)
	if code != 200 || !strings.Contains(string(body), `"accepted":true`) {
		t.Fatalf("record: %d %s", code, body)
	}
	if code, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/observations", runtimeToken, obs); code != http.StatusForbidden {
		t.Fatalf("runtime role: %d %s", code, body)
	}
	session := e.login(t, coder.User{ID: member, Username: "r45http", Status: "active"})
	code, body = e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backup-settings", session, nil)
	if code != 200 || !strings.Contains(string(body), `"scheduled"`) || !strings.Contains(string(body), `"longhorn_backup_completed"`) || !strings.Contains(string(body), `"last_confirmed_success_at"`) {
		t.Fatalf("settings: %d %s", code, body)
	}
	bad := map[string]any{}
	for k, v := range obs {
		bad[k] = v
	}
	bad["volume"] = "pv-other"
	if code, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/observations", storageToken, bad); code != http.StatusConflict {
		t.Fatalf("volume mismatch: %d %s", code, body)
	}
	bad["volume"] = volume
	bad["reason_code"] = "raw longhorn error"
	if code, _ := e.serviceDo(t, "POST", "/internal/v1/storage/home/backups/observations", storageToken, bad); code != http.StatusBadRequest {
		t.Fatalf("reason enum: %d", code)
	}
}
