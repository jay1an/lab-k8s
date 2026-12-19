package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/google/uuid"
)

func helperExchangeServer(t *testing.T, exchange any) *fixture {
	t.Helper()
	body, _ := json.Marshal(map[string]any{"allow": true, "spec_revision": 1, "build_id": "b", "namespace": "ns",
		"home_claim": "home", "home_volume": "pv", "uid": 10001, "gid": 10001,
		"reservation": map[string]any{"id": uuid.NewString()}, "exchange": exchange})
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write(body)
	}))
	t.Cleanup(srv.Close)
	return &fixture{url: srv.URL, token: "t", subject: uuid.New(), ws: uuid.New(), build: uuid.New(), tpl: uuid.New()}
}

func TestHelperExchangeOutputKeys(t *testing.T) {
	storage := strings.Repeat("a", 32)
	f := helperExchangeServer(t, map[string]any{"storage_id": storage, "claim": "exchange-" + storage, "posix_uid": 10001, "capacity_bytes": int64(10737418240), "generation": 3, "phase": "ready"})
	code, out, errs := runHelper(t, f, map[string]string{"owner_id": f.subject.String(), "template_id": f.tpl.String()})
	if code != 0 {
		t.Fatalf("helper failed: %s", errs)
	}
	var result map[string]string
	if err := json.Unmarshal([]byte(out), &result); err != nil {
		t.Fatal(err)
	}
	if result["exchange_ready"] != "true" || result["exchange_claim"] != "exchange-"+storage ||
		result["exchange_storage_id"] != storage || result["exchange_generation"] != "3" {
		t.Fatalf("exchange external keys wrong: %v", result)
	}
}

func TestHelperExchangeNonReadyIsFalseAndEmpty(t *testing.T) {
	for _, ex := range []any{nil, map[string]any{"storage_id": strings.Repeat("b", 32), "claim": "exchange-" + strings.Repeat("b", 32), "generation": 1, "phase": "pending"}, map[string]any{"storage_id": strings.Repeat("c", 32), "claim": "exchange-" + strings.Repeat("c", 32), "generation": 2, "phase": "revoked"}} {
		f := helperExchangeServer(t, ex)
		code, out, errs := runHelper(t, f, map[string]string{"owner_id": f.subject.String(), "template_id": f.tpl.String()})
		if code != 0 {
			t.Fatalf("helper failed: %s", errs)
		}
		var result map[string]string
		if err := json.Unmarshal([]byte(out), &result); err != nil {
			t.Fatal(err)
		}
		if result["exchange_ready"] != "false" || result["exchange_claim"] != "" || result["exchange_storage_id"] != "" || result["exchange_generation"] != "" {
			t.Fatalf("non-ready exchange must be false/empty: %v", result)
		}
	}
}

func TestHelperRejectsIncompleteReadyExchange(t *testing.T) {
	storage := strings.Repeat("d", 32)
	f := helperExchangeServer(t, map[string]any{"storage_id": storage, "claim": "wrong-claim", "generation": 1, "phase": "ready"})
	code, _, errs := runHelper(t, f, map[string]string{"owner_id": f.subject.String(), "template_id": f.tpl.String()})
	if code == 0 || !strings.Contains(errs, "incomplete exchange constraints") {
		t.Fatalf("incomplete ready exchange accepted: code=%d err=%s", code, errs)
	}
}
