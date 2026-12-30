package httpapi_test

import (
	"bytes"
	"encoding/json"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/credits"
	"lab.internal/lab-policy/internal/store"
)

func TestCreditOwnershipAdditionAndReplay(t *testing.T) {
	e := newEnv(t)
	path, admin, owner := openSettings(t, e)
	student := e.login(t, coder.User{ID: owner, Username: "edit-owner", Status: "active"})
	anon := e.login(t, coder.User{ID: uuid.New(), Username: "other-owner", Status: "active"})
	const mine = "/api/v2/lab/platform/me/gpu-credits"
	target := path + "/gpu-credits"
	check := func(token, verb, path string, data any, want int) []byte {
		t.Helper()
		code, raw := e.userDo(t, verb, path, token, data)
		if code != want {
			t.Fatalf("%s %d, want %d %s", path, code, want, raw)
		}
		return raw
	}
	for _, token := range []string{anon, student} {
		check(token, "GET", target, nil, 403)
		check(token, "POST", target+"/additions", nil, 403)
		check(token, "GET", mine+"?owner="+owner.String(), nil, 400)
		check(token, "GET", mine+"?period=2026-13", nil, 400)
	}
	check("", "GET", mine, nil, 401)
	read := func(token, route string) store.CreditStatement {
		t.Helper()
		raw := check(token, "GET", route, nil, 200)
		var v store.CreditStatement
		if json.Unmarshal(raw, &v) != nil || !v.Simulated || bytes.Contains(raw, []byte("private test")) {
			t.Fatal("unsafe statement", string(raw))
		}
		return v
	}
	before := memberSettings(t, e, path, admin)
	now := e.srv.Now()
	bonus := store.CreditAddition{ID: uuid.New(), Period: credits.Month(now), Credits: 15, Reason: "private test"}
	post := func(want int) { t.Helper(); check(admin, "POST", target+"/additions", bonus, want) }
	post(200)
	post(200)
	bonus.Credits++
	post(409)
	bonus.Period, bonus.ID = credits.Month(now.Add(40*24*time.Hour)), uuid.New()
	post(409)
	if a, b := read(admin, target), read(student, mine); a.Added != 15 || b.Added != 15 || b.Balance != 75*3600 || a.Balance != b.Balance {
		t.Fatal("addition", a, b)
	}
	if read(anon, mine).Added != 0 {
		t.Fatal("other account saw addition")
	}
	if before.Revision != memberSettings(t, e, path, admin).Revision {
		t.Fatal("addition changed permissions")
	}
}
