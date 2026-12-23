package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

func TestR50ExchangeHTTPStrictStatusAndObservation(t *testing.T) {
	e := newEnv(t)
	e.srv.ExchangeEnabled = true
	e.srv.Tokens["sync-token"] = "exchange-sync"
	e.srv.Tokens["restore-token"] = "exchange-restore"
	ctx := context.Background()
	admin := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, admin, "exchange-admin", ""); err != nil {
		t.Fatal(err)
	}
	if err := e.st.BootstrapAdmin(ctx, admin, "exchange-admin"); err != nil {
		t.Fatal(err)
	}
	target := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, target, "exchange-target", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY',uid=31041,gid=31041,hard_limit_bytes=10737418240,enforce='project_quota',backend_kind='nfs',volume_name='home-x' WHERE coder_user_id=$1`, target); err != nil {
		t.Fatal(err)
	}
	tok := e.login(t, coder.User{ID: admin, Username: "exchange-admin", Status: "active"})
	storage := "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
	body := map[string]any{"issuer": "https://idp.example.invalid/realms/lab", "subject": "sub-x", "storage_id": storage, "coder_uuid": target.String(), "nc_uid": "nc-x", "posix_uid": 31041, "active": true, "group_present": true}
	code, raw := e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/exchange/bindings", tok, body)
	if code != http.StatusOK {
		t.Fatalf("import: %d %s", code, raw)
	}
	// The self-service view is consumer-facing. No binding identifiers or
	// other users' paths, including for administrators.
	self := e.login(t, coder.User{ID: target, Username: "exchange-target", Status: "active"})
	e.srv.PublicVolumeClaims = map[uuid.UUID][]string{target: {"models"}, admin: {"datasets"}}
	checkPaths := func(session string, bytes float64, models bool) {
		t.Helper()
		status, body := e.userDo(t, http.MethodGet, "/api/v2/lab/platform/me/storage-access", session, nil)
		var got map[string]any
		if status != http.StatusOK || json.Unmarshal(body, &got) != nil || len(got) != 3 ||
			got["exchange_bytes"] != bytes || got["models"] != models || got["datasets"] != !models {
			t.Fatalf("storage access %d %s", status, body)
		}
	}
	checkPaths(self, 0, true) // pending observation
	// JSON string "false" must not be coerced to a boolean.
	bad := map[string]any{"issuer": "https://idp.example.invalid/realms/lab", "subject": "sub-x", "storage_id": storage, "coder_uuid": target.String(), "nc_uid": "nc-x", "posix_uid": 31041, "active": "false", "group_present": true}
	if code, _ := e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/exchange/bindings", tok, bad); code != http.StatusBadRequest {
		t.Fatalf("string active accepted: %d", code)
	}
	obs := map[string]any{"storage_id": storage, "coder_uuid": target.String(), "namespace": "coder-u-" + target.String(), "claim": "exchange-" + storage, "posix_uid": 31041, "capacity_bytes": 10737418240, "generation": 1, "pvc_uid": "00000000-0000-0000-0000-000000000065", "volume_handle": "pvc-00000000-0000-0000-0000-000000000065"}
	code, raw = e.serviceDo(t, http.MethodPost, "/internal/v1/storage/exchange/observations", "storage-token-0000000000000002", obs)
	if code != http.StatusOK {
		t.Fatalf("observation: %d %s", code, raw)
	}
	code, raw = e.serviceDo(t, http.MethodGet, "/internal/v1/runtime/desired-state", "runtime-token-0000000000000001", nil)
	if code != http.StatusOK {
		t.Fatalf("desired: %d", code)
	}
	var state struct {
		Users []struct {
			Exchange *struct {
				Phase string `json:"phase"`
			} `json:"exchange"`
		} `json:"users"`
	}
	if err := json.Unmarshal(raw, &state); err != nil {
		t.Fatal(err)
	}
	found := false
	for _, u := range state.Users {
		if u.Exchange != nil && u.Exchange.Phase == "ready" {
			found = true
		}
	}
	if !found {
		t.Fatalf("ready exchange missing from desired state: %s", raw)
	}
	checkPaths(self, 10737418240, true)
	checkPaths(tok, 0, false)
	// Switching the pilot off must not keep advertising ready mounts, while
	// the admin revocation path remains available.
	e.srv.ExchangeEnabled = false
	checkPaths(self, 0, true)
	code, raw = e.serviceDo(t, http.MethodGet, "/internal/v1/runtime/desired-state", "runtime-token-0000000000000001", nil)
	if code != http.StatusOK {
		t.Fatalf("desired off: %d", code)
	}
	state = struct {
		Users []struct {
			Exchange *struct {
				Phase string `json:"phase"`
			} `json:"exchange"`
		} `json:"users"`
	}{}
	if err := json.Unmarshal(raw, &state); err != nil {
		t.Fatal(err)
	}
	readyWhileOff := false
	for _, u := range state.Users {
		if u.Exchange != nil && u.Exchange.Phase == "ready" {
			readyWhileOff = true
		}
	}
	if readyWhileOff {
		t.Fatalf("ready advertised while pilot disabled: %s", raw)
	}
	// normal sync cannot restore; explicit restore role can.
	code, raw = e.userDo(t, http.MethodPost, "/api/v2/lab/platform/admin/exchange/"+storage+"/revoke", tok, nil)
	if code != http.StatusOK {
		t.Fatalf("revoke while disabled: %d %s", code, raw)
	}
	e.srv.ExchangeEnabled = true
	checkPaths(self, 0, true) // revoked
	statusBody := map[string]any{"storage_id": storage, "active": true, "group_present": true, "expected_generation": 2}
	if code, _ := e.serviceDo(t, http.MethodPost, "/internal/v1/storage/exchange/status", "sync-token", map[string]any{"storage_id": storage, "active": "true", "group_present": true}); code != http.StatusBadRequest {
		t.Fatalf("string status accepted: %d", code)
	}
	if code, _ := e.serviceDo(t, http.MethodPost, "/internal/v1/storage/exchange/"+storage+"/restore", "sync-token", nil); code != http.StatusForbidden {
		t.Fatalf("ordinary sync restored: %d", code)
	}
	code, raw = e.serviceDo(t, http.MethodPost, "/internal/v1/storage/exchange/"+storage+"/restore", "restore-token", nil)
	if code != http.StatusOK {
		t.Fatalf("restore: %d %s", code, raw)
	}
	_ = statusBody
}
