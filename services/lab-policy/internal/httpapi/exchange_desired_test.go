package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/store"
)

func TestR50ExchangeDesiredFullAccountDisabledHTTP(t *testing.T) {
	e := newEnv(t)
	e.srv.ExchangeEnabled = true
	ctx := context.Background()
	u := uuid.New()
	unbound := uuid.New()
	for i, id := range []uuid.UUID{u, unbound} {
		if _, err := e.st.EnsureSubject(ctx, id, "desired-"+string(rune('a'+i)), ""); err != nil {
			t.Fatal(err)
		}
		if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY',uid=$2,gid=$2 WHERE coder_user_id=$1`, id, 31091+i); err != nil {
			t.Fatal(err)
		}
	}
	storage := "abababababababababababababababab"
	active, group := true, true
	rec, err := e.st.ImportExchangeBinding(ctx, store.ExchangeImportInput{Issuer: "https://idp.example.invalid/realms/lab", Subject: "sub-http-desired", StorageID: storage,
		CoderUUID: u.String(), NCUID: "nc-http-desired", PosixUID: 31091, Active: &active, GroupPresent: &group}, uuid.New(), e.now)
	if err != nil {
		t.Fatal(err)
	}
	ready, err := e.st.RecordExchangeObservation(ctx, store.ExchangeObservation{StorageID: storage, CoderUUID: u.String(), Namespace: rec.Namespace, Claim: rec.Claim,
		PosixUID: 31091, CapacityBytes: store.ExchangeCapacityBytes, Generation: 1, PVCUID: "00000000-0000-0000-0000-000000000065", VolumeHandle: "pvc-00000000-0000-0000-0000-000000000065"}, e.now)
	if err != nil {
		t.Fatal(err)
	}
	type desiredUser struct {
		UserID   string `json:"user_id"`
		Status   string `json:"status"`
		Exchange *struct {
			Phase               string `json:"phase"`
			Generation          int64  `json:"generation"`
			FullAccountDisabled bool   `json:"full_account_disabled"`
		} `json:"exchange"`
	}
	read := func() (desiredUser, desiredUser, []byte) {
		code, raw := e.serviceDo(t, http.MethodGet, "/internal/v1/runtime/desired-state", runtimeToken, nil)
		if code != http.StatusOK {
			t.Fatalf("desired: %d %s", code, raw)
		}
		var ds struct {
			Users []desiredUser `json:"users"`
		}
		if err := json.Unmarshal(raw, &ds); err != nil {
			t.Fatal(err)
		}
		var bound, other desiredUser
		for _, row := range ds.Users {
			if row.UserID == u.String() {
				bound = row
			}
			if row.UserID == unbound.String() {
				other = row
			}
		}
		return bound, other, raw
	}
	bound, other, raw := read()
	if bound.Exchange == nil || bound.Exchange.FullAccountDisabled || bound.Exchange.Phase != "ready" || bound.Exchange.Generation != 1 {
		t.Fatalf("ready desired: %s", raw)
	}
	if other.Exchange != nil {
		t.Fatalf("unbound gained exchange: %s", raw)
	}
	statusBefore := bound.Status
	gen := ready.Generation
	if _, err := e.st.SyncExchangeStatus(ctx, storage, false, true, &gen, uuid.New(), e.now); err != nil {
		t.Fatal(err)
	}
	bound, _, raw = read()
	if bound.Exchange == nil || !bound.Exchange.FullAccountDisabled || bound.Exchange.Phase != "revoked" || bound.Exchange.Generation != 2 {
		t.Fatalf("account-disabled desired: %s", raw)
	}
	if bound.Status != statusBefore {
		t.Fatalf("global account status changed: %q -> %q", statusBefore, bound.Status)
	}
	gen = 2
	if _, err := e.st.SyncExchangeStatus(ctx, storage, true, false, &gen, uuid.New(), e.now); err != nil {
		t.Fatal(err)
	}
	bound, _, raw = read()
	if bound.Exchange == nil || bound.Exchange.FullAccountDisabled || bound.Exchange.Phase != "revoked" || bound.Exchange.Generation != 3 {
		t.Fatalf("group-removed desired: %s", raw)
	}
	gen = 3
	if _, err := e.st.SyncExchangeStatus(ctx, storage, true, true, &gen, uuid.New(), e.now); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.RevokeExchange(ctx, storage, uuid.New(), e.now); err != nil {
		t.Fatal(err)
	}
	manual, err := e.st.GetExchangeRecordByStorageID(ctx, storage)
	if err != nil {
		t.Fatal(err)
	}
	gen = manual.Generation
	if _, err := e.st.SyncExchangeStatus(ctx, storage, true, true, &gen, uuid.New(), e.now); err != nil {
		t.Fatal(err)
	}
	bound, _, raw = read()
	if bound.Exchange == nil || bound.Exchange.FullAccountDisabled || bound.Exchange.Phase != "revoked" {
		t.Fatalf("manual/reenabled desired: %s", raw)
	}
}
