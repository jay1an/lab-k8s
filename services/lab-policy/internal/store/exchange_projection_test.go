package store_test

import (
	"context"
	"encoding/json"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

func TestR50ExchangeDesiredFullAccountDisabledProjection(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC()
	u := exchangeUser(t, st, 31081)
	unbound := exchangeUser(t, st, 31082)
	storage := "ffffffffffffffffffffffffffffffff"
	issuer := "https://idp.example.invalid/realms/lab"
	subject := "sub-projection"
	active, group := true, true
	rec, err := st.ImportExchangeBinding(ctx, store.ExchangeImportInput{Issuer: issuer, Subject: subject, StorageID: storage,
		CoderUUID: u.String(), NCUID: "nc-projection", PosixUID: 31081, Active: &active, GroupPresent: &group}, uuid.New(), now)
	if err != nil {
		t.Fatal(err)
	}
	obs := store.ExchangeObservation{StorageID: storage, CoderUUID: u.String(), Namespace: rec.Namespace, Claim: rec.Claim, PosixUID: 31081,
		CapacityBytes: store.ExchangeCapacityBytes, Generation: 1, PVCUID: "00000000-0000-0000-0000-000000000065", VolumeHandle: "pvc-00000000-0000-0000-0000-000000000065"}
	if _, err := st.RecordExchangeObservation(ctx, obs, now); err != nil {
		t.Fatal(err)
	}

	snapshot := func() (*store.DesiredStateUser, map[string]any) {
		t.Helper()
		ds, err := st.DesiredStateSnapshot(ctx)
		if err != nil {
			t.Fatal(err)
		}
		var found *store.DesiredStateUser
		for i := range ds.Users {
			if ds.Users[i].UserID == u {
				found = &ds.Users[i]
			}
		}
		if found == nil || found.Exchange == nil {
			t.Fatal("bound user lacks exchange projection")
		}
		raw, err := json.Marshal(found)
		if err != nil {
			t.Fatal(err)
		}
		var decoded map[string]any
		if err := json.Unmarshal(raw, &decoded); err != nil {
			t.Fatal(err)
		}
		ex, _ := decoded["exchange"].(map[string]any)
		// Independent W3-shaped JSON decode: the additive boolean must survive
		// the wire without consulting any global user.status field.
		var w3 struct {
			FullAccountDisabled bool   `json:"full_account_disabled"`
			Phase               string `json:"phase"`
			Generation          int64  `json:"generation"`
		}
		exRaw, _ := json.Marshal(ex)
		if err := json.Unmarshal(exRaw, &w3); err != nil {
			t.Fatal(err)
		}
		if w3.Phase != ex["phase"] || w3.Generation != int64(ex["generation"].(float64)) {
			t.Fatalf("inconsistent projection: %v", ex)
		}
		return found, ex
	}

	user, ex := snapshot()
	statusBefore := user.Status
	if ex["full_account_disabled"] != false || ex["phase"] != "ready" {
		t.Fatalf("initial projection: %v", ex)
	}

	// Explicit Keycloak account disable: only full_account_disabled changes; the
	// global account status is not rewritten by exchange synchronization.
	gen := int64(1)
	if _, err := st.SyncExchangeStatus(ctx, storage, false, true, &gen, uuid.New(), now); err != nil {
		t.Fatal(err)
	}
	user, ex = snapshot()
	if ex["full_account_disabled"] != true || ex["phase"] != "revoked" || ex["generation"].(float64) != 2 {
		t.Fatalf("account-disabled projection: %v", ex)
	}
	if user.Status != statusBefore {
		t.Fatalf("exchange changed global account status: %q -> %q", statusBefore, user.Status)
	}
	// Same event replay does not advance generation or flip the fact.
	if _, err := st.SyncExchangeStatus(ctx, storage, false, true, &gen, uuid.New(), now); err == nil {
		t.Fatal("stale expected generation accepted")
	}

	// Active account but only the authorization group removed: account itself
	// is not fully disabled.
	gen = 2
	if _, err := st.SyncExchangeStatus(ctx, storage, true, false, &gen, uuid.New(), now); err != nil {
		t.Fatal(err)
	}
	_, ex = snapshot()
	if ex["full_account_disabled"] != false || ex["phase"] != "revoked" || ex["generation"].(float64) != 3 {
		t.Fatalf("group-removed projection: %v", ex)
	}

	// Restore group then manual revoke: identity is active, so full account is false.
	gen = 3
	if _, err := st.SyncExchangeStatus(ctx, storage, true, true, &gen, uuid.New(), now); err != nil {
		t.Fatal(err)
	}
	if _, err := st.RevokeExchange(ctx, storage, uuid.New(), now); err != nil {
		t.Fatal(err)
	}
	manual, err := st.GetExchangeRecordByStorageID(ctx, storage)
	if err != nil {
		t.Fatal(err)
	}
	if !manual.ManualRevoked || !manual.IdentityActive || !manual.GroupPresent {
		t.Fatalf("manual record: %+v", manual)
	}
	_, ex = snapshot()
	if ex["full_account_disabled"] != false || ex["phase"] != "revoked" {
		t.Fatalf("manual projection: %v", ex)
	}
	// Re-enable identity/group without explicit restore: phase must stay revoked.
	gen = manual.Generation
	if _, err := st.SyncExchangeStatus(ctx, storage, true, true, &gen, uuid.New(), now); err != nil {
		t.Fatal(err)
	}
	_, ex = snapshot()
	if ex["full_account_disabled"] != false || ex["phase"] != "revoked" {
		t.Fatalf("reenabled projection auto-restored: %v", ex)
	}
	// Unbound user retains the old shape with no exchange key.
	ds, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	for _, row := range ds.Users {
		if row.UserID == unbound {
			raw, _ := json.Marshal(row)
			var decoded map[string]any
			if err := json.Unmarshal(raw, &decoded); err != nil {
				t.Fatal(err)
			}
			if _, has := decoded["exchange"]; has {
				t.Fatalf("unbound user gained exchange: %s", raw)
			}
			return
		}
	}
	t.Fatal("unbound user missing")
}
