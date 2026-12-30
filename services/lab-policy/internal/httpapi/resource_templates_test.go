package httpapi_test

import (
	"bytes"
	"encoding/json"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/store"
)

const templateRoot = "/api/v2/lab/platform/admin/resource-templates"

func templateBody(credits int) map[string]any {
	return map[string]any{"name": "图形实验", "cores": 6, "memory_gib": 22, "workspaces": 3, "home_gib": 30, "gpus": 0, "training": "", "monthly_credits": credits}
}

func putTemplate(t *testing.T, e *env, admin, key string, revision, credits int) {
	t.Helper()
	code, body := e.userDo(t, "PUT", templateRoot+"/"+key, admin, map[string]any{"expected_revision": revision, "spec": templateBody(credits)})
	var row store.ResourceTemplate
	if code != 200 || json.Unmarshal(body, &row) != nil || row.ID.String() != key || row.Revision != int64(revision+1) || row.MonthlyCredits != credits {
		t.Fatalf("template save %d %s", code, body)
	}
}
func archiveTemplate(t *testing.T, e *env, admin, key string, revision int) {
	t.Helper()
	if code, body := e.userDo(t, "POST", templateRoot+"/"+key+"/archive", admin, map[string]int{"expected_revision": revision}); code != 200 {
		t.Fatalf("archive %d %s", code, body)
	}
}

func TestResourceTemplateBoundaries(t *testing.T) {
	e, admin := memberAdmin(t)
	student := e.login(t, coder.User{ID: uuid.New(), Username: "ordinary", Status: "active"})
	key := uuid.NewString()
	path := templateRoot + "/" + key
	check := func(token, verb, url string, data any, status int, reason string) {
		t.Helper()
		code, body := e.userDo(t, verb, url, token, data)
		if code != status || !bytes.Contains(body, []byte(reason)) {
			t.Fatalf("%s %s: HTTP %d %s", verb, url, code, body)
		}
	}
	check(student, "GET", templateRoot, nil, 403, "")
	check(student, "PUT", path, nil, 403, "")
	check(student, "POST", path+"/archive", nil, 403, "")
	check(admin, "GET", templateRoot, nil, 200, `"items":[]`)
	for k, v := range map[string]any{"name": " ", "memory_gib": 0, "workspaces": 0, "home_gib": 0, "gpus": 3, "training": "invalid", "monthly_credits": nil, "tier": "advanced", "cores": -1} {
		spec := templateBody(20)
		spec[k] = v
		check(admin, "PUT", path, map[string]any{"expected_revision": 0, "spec": spec}, 400, "")
	}
	putTemplate(t, e, admin, key, 0, 0)
	check(admin, "GET", templateRoot, nil, 200, "图形实验")
	check(admin, "PUT", templateRoot+"/"+uuid.NewString(), map[string]any{"expected_revision": 0, "spec": templateBody(2)}, 409, "template_name")
	putTemplate(t, e, admin, key, 1, 2)
	check(admin, "PUT", path, map[string]any{"expected_revision": 1, "spec": templateBody(3)}, 409, "template_changed")
	check(admin, "POST", path+"/archive", map[string]int{"expected_revision": 1}, 409, "template_changed")
	archiveTemplate(t, e, admin, key, 2)
	check(admin, "GET", templateRoot, nil, 200, `"items":[]`)
	check(admin, "PUT", path, map[string]any{"expected_revision": 0, "spec": templateBody(0)}, 409, "template_changed")
	putTemplate(t, e, admin, uuid.NewString(), 0, 1)
}

func TestMonthlyCreditEditIsVersioned(t *testing.T) {
	e := newEnv(t)
	path, admin, owner := openSettings(t, e)
	before := memberSettings(t, e, path, admin)
	for _, n := range []int{-1, 1_000_001, 0, 20} {
		code, body := e.userDo(t, "PATCH", path+"/settings", admin, map[string]any{"monthly_credits": n, "expected_revision": before.Revision, "reason": "simulation"})
		if (n < 0 || n > 1_000_000) && code != 400 || n == 0 && code != 200 || n == 20 && code != 409 {
			t.Fatalf("monthly credit %d: %d %s", n, code, body)
		}
	}
	d, err := e.st.AccountDetails(t.Context(), owner)
	if err != nil || d.MonthlyCredits != 0 || *d.Account.Limits.CPUMillicores != 2000 {
		t.Fatal("credit edit changed compute rights", err)
	}
}
