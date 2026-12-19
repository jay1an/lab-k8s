package store_test

import (
	"context"
	"encoding/json"
	"fmt"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

func exchangeUser(t *testing.T, st *store.PG, uid int) uuid.UUID {
	t.Helper()
	ctx := context.Background()
	u := uuid.New()
	if _, err := st.EnsureSubject(ctx, u, fmt.Sprintf("exchange-%d", uid), ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, st, u)
	if _, err := st.Pool().Exec(ctx, `UPDATE homes SET uid=$2,gid=$2 WHERE coder_user_id=$1`, u, uid); err != nil {
		t.Fatal(err)
	}
	return u
}

func exchangeInput(u uuid.UUID, storage, nc, issuer, subject string, posix int, active, group bool) store.ExchangeImportInput {
	return store.ExchangeImportInput{Issuer: issuer, Subject: subject, StorageID: storage, CoderUUID: u.String(), NCUID: nc, PosixUID: posix, Active: &active, GroupPresent: &group}
}

func TestR50ExchangeLifecycleDesiredAndConstraints(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC()
	u := exchangeUser(t, st, 31011)
	issuer, subject := "https://idp.example.invalid/realms/lab", "sub-1"
	storage := "11111111111111111111111111111111"
	rec, err := st.ImportExchangeBinding(ctx, exchangeInput(u, storage, "nc-1", issuer, subject, 31011, true, true), uuid.New(), now)
	if err != nil {
		t.Fatal(err)
	}
	if rec.Phase != "pending" || rec.Generation != 1 || !rec.Enabled {
		t.Fatalf("unexpected pending record: %+v", rec)
	}
	if rec.Claim != "exchange-"+storage || rec.Namespace != "coder-u-"+u.String() {
		t.Fatalf("derived identity wrong: %+v", rec)
	}
	b, err := st.GetExchangeBinding(ctx, u)
	if err != nil || b == nil || b.StorageID != storage {
		t.Fatalf("binding: %+v %v", b, err)
	}
	ds, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	revAfterImport := ds.Revision
	var found *store.ExchangeProjection
	for _, row := range ds.Users {
		if row.UserID == u {
			found = row.Exchange
		}
	}
	if found == nil || found.Phase != "pending" || found.Claim != rec.Claim || found.CapacityBytes != store.ExchangeCapacityBytes {
		t.Fatalf("desired exchange: %+v", found)
	}
	// A user without a binding must retain the old JSON shape.
	var old *store.DesiredStateUser
	for i := range ds.Users {
		if ds.Users[i].UserID != u {
			old = &ds.Users[i]
		}
	}
	if old != nil {
		raw, _ := json.Marshal(old)
		if string(raw) == "" || contains(string(raw), `"exchange"`) {
			t.Fatalf("unexpected exchange in old user: %s", raw)
		}
	}
	obs := store.ExchangeObservation{StorageID: storage, CoderUUID: u.String(), Namespace: rec.Namespace, Claim: rec.Claim, PosixUID: 31011, CapacityBytes: store.ExchangeCapacityBytes, Generation: 1, PVCUID: "00000000-0000-0000-0000-000000000065", VolumeHandle: "pvc-00000000-0000-0000-0000-000000000065"}
	bad := obs
	bad.CapacityBytes = 100
	if _, err := st.RecordExchangeObservation(ctx, bad, now); err == nil {
		t.Fatal("bad capacity accepted")
	}
	bad = obs
	bad.PVCUID = ""
	if _, err := st.RecordExchangeObservation(ctx, bad, now); err == nil {
		t.Fatal("empty pvc accepted")
	}
	ready, err := st.RecordExchangeObservation(ctx, obs, now)
	if err != nil || ready.Phase != "ready" || ready.PVCUID != obs.PVCUID {
		t.Fatalf("ready: %+v %v", ready, err)
	}
	ds2, err := st.DesiredStateSnapshot(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if ds2.Revision <= revAfterImport {
		t.Fatalf("exchange update did not advance desired revision: %d <= %d", ds2.Revision, revAfterImport)
	}
	if again, err := st.RecordExchangeObservation(ctx, obs, now); err != nil || again.Generation != 1 {
		t.Fatalf("idempotent observation: %+v %v", again, err)
	}
	other := obs
	other.PVCUID = "00000000-0000-0000-0000-000000000066"
	other.VolumeHandle = "pvc-other"
	if _, err := st.RecordExchangeObservation(ctx, other, now); err == nil {
		t.Fatal("volume replacement accepted")
	}
	// Identity/group changes are independent; neither revives a revoked manual flag.
	gen := int64(1)
	active := false
	group := true
	r1, err := st.SyncExchangeStatus(ctx, storage, active, group, &gen, uuid.New(), now)
	if err != nil || r1.Enabled || r1.Phase != "revoked" || r1.Generation != 2 {
		t.Fatalf("disable: %+v %v", r1, err)
	}
	gen = 1
	r2, err := st.SyncExchangeStatus(ctx, storage, false, true, &gen, uuid.New(), now)
	if err == nil {
		t.Fatalf("stale generation accepted: %+v", r2)
	}
	gen = 2
	r3, err := st.SyncExchangeStatus(ctx, storage, true, true, &gen, uuid.New(), now)
	if err != nil || !r3.Enabled || r3.Phase != "revoked" || r3.Generation != 3 {
		t.Fatalf("reactivation must stay revoked: %+v %v", r3, err)
	}
	if _, err := st.RecordExchangeObservation(ctx, obs, now); err == nil {
		t.Fatal("observation after revocation accepted")
	}
	rv, err := st.RevokeExchange(ctx, storage, uuid.New(), now)
	if err != nil || !rv.ManualRevoked || rv.Enabled || rv.Phase != "revoked" {
		t.Fatalf("revoke: %+v %v", rv, err)
	}
	// restore is explicit and resets to pending with no PVC identity
	rst, err := st.RestoreExchange(ctx, storage, uuid.New(), now)
	if err != nil || rst.Phase != "pending" || rst.PVCUID != "" || rst.VolumeHandle != "" || rst.ManualRevoked {
		t.Fatalf("restore: %+v %v", rst, err)
	}
}
func contains(s, sub string) bool {
	return len(s) >= len(sub) && (s == sub || (len(s) > 0 && (s[0] == sub[0] && contains(s[1:], sub) || len(s) >= len(sub) && stringIndex(s, sub) >= 0)))
}
func stringIndex(s, sub string) int {
	for i := 0; i+len(sub) <= len(s); i++ {
		if s[i:i+len(sub)] == sub {
			return i
		}
	}
	return -1
}

func TestR50ExchangeUniqueIdentityAndConcurrentImport(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	now := time.Now().UTC()
	u1 := exchangeUser(t, st, 31021)
	u2 := exchangeUser(t, st, 31022)
	issuer := "https://idp.example.invalid/realms/lab"
	if _, err := st.ImportExchangeBinding(ctx, exchangeInput(u1, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "nc-a", issuer, "sub-a", 31021, true, true), uuid.New(), now); err != nil {
		t.Fatal(err)
	}
	// cross-user reuse of nc_uid/issuer+subject or a mismatched home UID must fail
	if _, err := st.ImportExchangeBinding(ctx, exchangeInput(u2, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "nc-a", issuer, "sub-b", 31022, true, true), uuid.New(), now); err == nil {
		t.Fatal("reused nc_uid accepted")
	}
	if _, err := st.ImportExchangeBinding(ctx, exchangeInput(u2, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "nc-b", issuer, "sub-a", 31022, true, true), uuid.New(), now); err == nil {
		t.Fatal("reused issuer+subject accepted")
	}
	if _, err := st.ImportExchangeBinding(ctx, exchangeInput(u2, "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb", "nc-b", issuer, "sub-b", 999, true, true), uuid.New(), now); err == nil {
		t.Fatal("service UID accepted")
	}
	// concurrent fresh imports of one binding: one row, no duplicate/error
	u3 := exchangeUser(t, st, 31023)
	storage := "cccccccccccccccccccccccccccccccc"
	in := exchangeInput(u3, storage, "nc-c", issuer, "sub-c", 31023, true, true)
	var wg sync.WaitGroup
	errs := make(chan error, 8)
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			_, err := st.ImportExchangeBinding(ctx, in, uuid.New(), now)
			if err != nil {
				errs <- err
			}
		}()
	}
	wg.Wait()
	close(errs)
	for err := range errs {
		t.Fatalf("concurrent import: %v", err)
	}
	list, err := st.ListExchangeBindings(ctx)
	if err != nil {
		t.Fatal(err)
	}
	count := 0
	for _, b := range list {
		if b.StorageID == storage {
			count++
		}
	}
	if count != 1 {
		t.Fatalf("duplicate bindings: %d", count)
	}
}
