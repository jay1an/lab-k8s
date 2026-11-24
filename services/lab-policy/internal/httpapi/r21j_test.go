package httpapi_test

import (
	"encoding/json"
	"net/http"
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestR21JHomeBackupListAndTargetSettings(t *testing.T) {
	t.Setenv("LAB_HOME_BACKUP_TARGET", "")
	e := newEnv(t)
	owner := uuid.New()
	tok := e.login(t, coder.User{ID: owner, Username: "j-owner", Status: "active"})
	if c, b := e.userDo(t, "GET", "/api/v2/lab/platform/me", tok, nil); c != 200 {
		t.Fatalf("me: %d %s", c, b)
	}
	c, b := e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backups", tok, nil)
	if c != 200 || !contains(string(b), `"items":[]`) {
		t.Fatalf("empty list: %d %s", c, b)
	}
	c, b = e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backup-settings", tok, nil)
	if c != 200 || !contains(string(b), `"target_configured":false`) || !contains(string(b), `"target_state":"UNAVAILABLE"`) {
		t.Fatalf("empty target settings: %d %s", c, b)
	}
	c, b = e.userDo(t, "PUT", "/api/v2/lab/platform/me/home/backup-settings", tok,
		map[string]any{"enabled": true, "frequency": "daily"})
	if c != 200 || !contains(string(b), `"target_configured":false`) || !contains(string(b), `"target_state":"UNAVAILABLE"`) {
		t.Fatalf("put empty target: %d %s", c, b)
	}
	// Rows of every status must scan (lease fields included) and active/latest resolve.
	if _, err := e.st.Pool().Exec(t.Context(), `INSERT INTO home_backups
		(backup_id,owner_id,status,trigger,generation,consistency_mode,completed_at,created_at,updated_at)
		VALUES ($1,$2,'READY','manual','gen-old','snapshot',now()-interval '1 hour',now()-interval '1 hour',now()-interval '1 hour'),
		       ($3,$2,'PENDING','manual','','',NULL,now(),now())`, uuid.New(), owner, uuid.New()); err != nil {
		t.Fatal(err)
	}
	c, b = e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backups", tok, nil)
	var list struct {
		Items  []map[string]any `json:"items"`
		Active map[string]any   `json:"active"`
		Latest map[string]any   `json:"latest"`
	}
	if c != 200 {
		t.Fatalf("list: %d %s", c, b)
	}
	if err := json.Unmarshal(b, &list); err != nil {
		t.Fatal(err)
	}
	if len(list.Items) != 2 || list.Active == nil || list.Active["status"] != "PENDING" || list.Latest == nil || list.Latest["status"] != "PENDING" {
		t.Fatalf("list active/latest: %s", b)
	}
	for _, key := range []string{"lease_id", "lease_until", "leased_until", "worker_id", "attempt", "claim", "volume"} {
		if strings.Contains(string(b), `"`+key+`"`) {
			t.Fatalf("public list leaked %s: %s", key, b)
		}
	}
	// RUNNING and terminal rows also use only the public whitelist.
	if _, err := e.st.Pool().Exec(t.Context(), `UPDATE home_backups SET status='RUNNING',attempt=2,
		lease_id=gen_random_uuid(),worker_id='w-internal',lease_until=now()+interval '5 minutes'
		WHERE owner_id=$1 AND status='PENDING'`, owner); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(t.Context(), `INSERT INTO home_backups
		(backup_id,owner_id,status,trigger,generation,consistency_mode,created_at,updated_at)
		VALUES ($1,$2,'FAILED','manual','','',now()-interval '2 hours',now()-interval '2 hours')`,
		uuid.New(), owner); err != nil {
		t.Fatal(err)
	}
	c, b = e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backups", tok, nil)
	if c != 200 || !strings.Contains(string(b), `"status":"RUNNING"`) || !strings.Contains(string(b), `"status":"FAILED"`) {
		t.Fatalf("running/failed list: %d %s", c, b)
	}
	for _, key := range []string{"lease_id", "lease_until", "leased_until", "worker_id", "attempt", "claim", "volume"} {
		if strings.Contains(string(b), `"`+key+`"`) {
			t.Fatalf("public list leaked %s: %s", key, b)
		}
	}
	c, b = e.userDo(t, "GET", "/api/v2/lab/platform/me/home/backup-settings", tok, nil)
	if c != 200 || !strings.Contains(string(b), `"status":"RUNNING"`) {
		t.Fatalf("settings active: %d %s", c, b)
	}
	for _, key := range []string{"lease_id", "lease_until", "leased_until", "worker_id", "attempt", "claim", "volume"} {
		if strings.Contains(string(b), `"`+key+`"`) {
			t.Fatalf("settings GET leaked %s: %s", key, b)
		}
	}
	c, b = e.userDo(t, "PUT", "/api/v2/lab/platform/me/home/backup-settings", tok, map[string]any{"enabled": true, "frequency": "hourly"})
	if c != 200 || !strings.Contains(string(b), `"status":"RUNNING"`) {
		t.Fatalf("settings put active: %d %s", c, b)
	}
	for _, key := range []string{"lease_id", "lease_until", "leased_until", "worker_id", "attempt", "claim", "volume"} {
		if strings.Contains(string(b), `"`+key+`"`) {
			t.Fatalf("settings PUT leaked %s: %s", key, b)
		}
	}
	// Configured target derives from startup env, not request input.
	t.Setenv("LAB_HOME_BACKUP_TARGET", "nfs://10.0.0.179/data/lab-longhorn-backup")
	e2 := newEnv(t)
	owner2 := uuid.New()
	tok2 := e2.login(t, coder.User{ID: owner2, Username: "j-owner2", Status: "active"})
	if c, b := e2.userDo(t, "GET", "/api/v2/lab/platform/me", tok2, nil); c != 200 {
		t.Fatalf("me2: %d %s", c, b)
	}
	c, b = e2.userDo(t, "GET", "/api/v2/lab/platform/me/home/backup-settings", tok2, nil)
	if c != 200 || !contains(string(b), `"target_configured":true`) || !contains(string(b), `"target_state":"READY"`) || !contains(string(b), `"enabled":false`) {
		t.Fatalf("configured target: %d %s", c, b)
	}
	c, b = e2.userDo(t, "PUT", "/api/v2/lab/platform/me/home/backup-settings", tok2, map[string]any{"enabled": true, "frequency": "weekly"})
	if c != 200 || !contains(string(b), `"target_configured":true`) || !contains(string(b), `"target_state":"READY"`) {
		t.Fatalf("put configured target: %d %s", c, b)
	}
	if c, _ := e2.userDo(t, "GET", "/api/v2/lab/platform/me/home/backups", tok2, nil); c != http.StatusOK {
		t.Fatalf("configured list: %d", c)
	}
}
