package httpapi_test

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

type settingsView struct {
	Revision string       `json:"settings_revision"`
	Limits   model.Budget `json:"limits"`
}

func memberSettings(t *testing.T, e *env, path, session string) settingsView {
	t.Helper()
	code, body := e.userDo(t, "GET", path, session, nil)
	var view settingsView
	if code != 200 || json.Unmarshal(body, &view) != nil {
		t.Fatalf("read initial settings: %d %s", code, body)
	}
	return view
}

func openSettings(t *testing.T, e *env) (string, string, uuid.UUID) {
	t.Helper()
	admin, owner := uuid.New(), uuid.New()
	if err := e.st.BootstrapAdmin(t.Context(), admin, "edit-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(t.Context(), owner, "edit-owner", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(t.Context(), "UPDATE budgets SET memory_bytes=2147483648,cpu_millicores=2000,scratch_bytes=4096 WHERE coder_user_id=$1", owner); err != nil {
		t.Fatal(err)
	}
	return "/api/v2/lab/platform/admin/users/" + owner.String(), e.login(t, coder.User{ID: admin, Username: "edit-admin", Status: "active"}), owner
}

func TestAdminStaleSettingsDoNotOverwriteNewLimits(t *testing.T) {
	e := newEnv(t)
	path, token, owner := openSettings(t, e)
	a := memberSettings(t, e, path, token)
	b := memberSettings(t, e, path, token)
	memory, cpu := int64(8<<30), int64(4000)
	a.Limits.MemoryBytes = &memory
	b.Limits.CPUMillicores = &cpu
	save := func(view settingsView) int {
		code, _ := e.userDo(t, "PATCH", path+"/settings", token, map[string]any{
			"limits": view.Limits, "expected_revision": view.Revision, "reason": "two open tabs",
		})
		return code
	}
	if code := save(a); code != 200 {
		t.Fatalf("first save status %d", code)
	}
	code := save(b)
	final := memberSettings(t, e, path, token)
	var audits int
	if err := e.st.Pool().QueryRow(t.Context(), "SELECT COUNT(*) FROM audit_events WHERE subject_id=$1 AND action='user.budget.update'", owner).Scan(&audits); err != nil {
		t.Fatal(err)
	}
	t.Logf("second save status %d, memory %d MiB, CPU %d, changes %d", code, *final.Limits.MemoryBytes>>20, *final.Limits.CPUMillicores, audits)
	if code != 409 || *final.Limits.MemoryBytes != memory || *final.Limits.CPUMillicores != 2000 || audits != 1 || final.Revision == a.Revision {
		t.Fatal("stale budget was not safely rejected")
	}
}

func TestAdminPartialLimitPreservesOtherFields(t *testing.T) {
	e := newEnv(t)
	path, token, _ := openSettings(t, e)
	a := memberSettings(t, e, path, token)
	code, _ := e.userDo(t, "PATCH", path+"/settings", token, map[string]any{
		"limits": map[string]any{"cpu_millicores": 2500}, "expected_revision": a.Revision, "reason": "just CPU",
	})
	after := memberSettings(t, e, path, token)
	if code != 200 || after.Limits.MemoryBytes == nil || *after.Limits.MemoryBytes != 2<<30 || after.Limits.ScratchBytes == nil || *after.Limits.ScratchBytes != 4096 || after.Limits.CPUMillicores == nil || *after.Limits.CPUMillicores != 2500 {
		t.Fatalf("CPU edit lost sibling limits, HTTP %d, memory missing %v, scratch missing %v", code, after.Limits.MemoryBytes == nil, after.Limits.ScratchBytes == nil)
	}
}

func settingsVersion(t *testing.T, e *env, id uuid.UUID) string {
	t.Helper()
	v, err := e.st.AccountDetails(t.Context(), id)
	if err != nil {
		t.Fatal(err)
	}
	revision, err := v.SettingsRevision()
	if err != nil {
		t.Fatal(err)
	}
	return revision
}

func TestAdminSettingsVersionScopesAndValidation(t *testing.T) {
	e := newEnv(t)
	path, token, owner := openSettings(t, e)
	a := memberSettings(t, e, path, token)
	if a.Revision == "" {
		t.Fatal("member detail missing settings revision")
	}
	other := uuid.New()
	if _, err := e.st.EnsureSubject(t.Context(), other, "second-owner", ""); err != nil {
		t.Fatal(err)
	}
	foreign := settingsVersion(t, e, other)
	request := func(version string, changes map[string]any, want int, reason string) {
		t.Helper()
		if version != "" {
			changes["expected_revision"] = version
		}
		changes["reason"] = "quota check"
		code, body := e.userDo(t, "PATCH", path+"/settings", token, changes)
		if code != want {
			t.Fatalf("%v: got %d %s, want %d", changes, code, body, want)
		}
		if reason != "" {
			var failure model.Error
			if json.Unmarshal(body, &failure) != nil || failure.Code != model.CodeConflict || failure.Details["reason"] != reason {
				t.Fatalf("wrong conflict: %s", body)
			}
		}
	}
	request("", map[string]any{"status": "active"}, 409, "settings_revision_required")
	request(foreign, map[string]any{"status": "suspended"}, 409, "settings_changed")
	for _, invalid := range []map[string]any{
		{}, {"tier": "wrong"}, {"tier": "gpu", "status": "suspended"}, {"status": "wrong"}, {"limits": map[string]any{}},
		{"limits": nil}, {"credits": 1, "status": "suspended"}, {"limits": map[string]any{"gpu_typo": 1}},
		{"limits": map[string]any{"gpu_premium": int64(1) << 31}},
		{"limits": map[string]any{"cpu_millicores": -1}},
		{"limits": map[string]any{"memory_bytes": 12.1}},
	} {
		request(a.Revision, invalid, 400, "")
	}
	// Ordinary workload reservations bump the ledger without editing policy.
	if _, err := e.st.Pool().Exec(t.Context(), "UPDATE ledger SET used_cpu=50,revision=revision+1 WHERE coder_user_id=$1", owner); err != nil {
		t.Fatal(err)
	}
	if fresh := memberSettings(t, e, path, token); fresh.Revision != a.Revision {
		t.Fatal("usage or a rejected edit invalidated the form")
	}
	request(a.Revision, map[string]any{"limits": map[string]any{"cpu_millicores": 0, "scratch_bytes": nil}}, 200, "")
	b := memberSettings(t, e, path, token)
	if b.Limits.CPUMillicores == nil || *b.Limits.CPUMillicores != 0 || b.Limits.ScratchBytes != nil || b.Limits.MemoryBytes == nil || *b.Limits.MemoryBytes != 2<<30 {
		t.Fatal("missing, null and zero were not distinguished")
	}
	request(a.Revision, map[string]any{"limits": map[string]any{"gpu_standard": 1}}, 409, "settings_changed")
	request(b.Revision, map[string]any{"limits": map[string]any{"gpu_standard": 1}}, 200, "")
	c := memberSettings(t, e, path, token)
	request(b.Revision, map[string]any{"status": "suspended"}, 409, "settings_changed")
	request(c.Revision, map[string]any{"status": "suspended"}, 200, "")
	request(c.Revision, map[string]any{"limits": map[string]any{"cpu_millicores": 1000}}, 409, "settings_changed")
	var audits int
	if err := e.st.Pool().QueryRow(t.Context(), "SELECT count(*) FROM audit_events WHERE subject_id=$1 AND resource_type='subject'", owner).Scan(&audits); err != nil || audits != 3 {
		t.Fatalf("expected 3 successful edits, got %d: %v", audits, err)
	}
}

func TestAdminSettingsLostResponseReplaysOriginalReceipt(t *testing.T) {
	e := newEnv(t)
	path, token, owner := openSettings(t, e)
	initial := memberSettings(t, e, path, token)
	payload, err := json.Marshal(map[string]any{
		"expected_revision": initial.Revision, "reason": "one submit",
		"limits": map[string]any{"cpu_millicores": 2500},
	})
	if err != nil {
		t.Fatal(err)
	}
	key := uuid.NewString()
	save := func(replay bool) []byte {
		t.Helper()
		req, err := http.NewRequestWithContext(t.Context(), "PATCH", e.public.URL+path+"/settings", bytes.NewReader(payload))
		if err != nil {
			t.Fatal(err)
		}
		req.Header.Set("Coder-Session-Token", token)
		req.Header.Set("Content-Type", "application/json")
		req.Header.Set("Idempotency-Key", key)
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer resp.Body.Close()
		data, err := io.ReadAll(resp.Body)
		if err != nil || resp.StatusCode != 200 || resp.Header.Get("Cache-Control") != "private, no-store" || (resp.Header.Get("Idempotency-Replayed") == "true") != replay {
			t.Fatalf("expected saved response (replayed=%t), got %d: %v", replay, resp.StatusCode, err)
		}
		return data
	}
	first := save(false)
	var written settingsView
	if json.Unmarshal(first, &written) != nil || written.Revision == "" || written.Revision == initial.Revision {
		t.Fatal("save response has no fresh revision")
	}
	second := save(true)
	var replay settingsView
	if json.Unmarshal(second, &replay) != nil || replay.Revision != written.Revision {
		t.Fatal("retry did not return the original settings revision")
	}
	var writes int
	if err := e.st.Pool().QueryRow(t.Context(), "SELECT count(*) FROM audit_events WHERE subject_id=$1 AND action='user.budget.update'", owner).Scan(&writes); err != nil || writes != 1 {
		t.Fatalf("unexpected write count %d, err %v", writes, err)
	}
}

// A pre-upgrade tab may still post the full old form. Keep the replacement
// endpoint read-only even if a new caller sends a revision to the old path.
func TestAdminSettingsDoNotDowngradeToReplacement(t *testing.T) {
	e := newEnv(t)
	path, token, _ := openSettings(t, e)
	before := memberSettings(t, e, path, token)
	for _, hasVersion := range []bool{false, true} {
		body := map[string]any{"reason": "cached editor", "limits": map[string]any{"cpu_millicores": 6000}}
		if hasVersion {
			body["expected_revision"] = before.Revision
		}
		code, response := e.userDo(t, "PATCH", path, token, body)
		var failure model.Error
		if code != 409 || json.Unmarshal(response, &failure) != nil || failure.Details["reason"] != "settings_revision_required" {
			t.Fatalf("legacy write: %d %s", code, response)
		}
	}
	if memberSettings(t, e, path, token).Revision != before.Revision {
		t.Fatal("retired endpoint changed settings")
	}
}
