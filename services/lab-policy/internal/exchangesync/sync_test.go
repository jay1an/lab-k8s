package exchangesync_test

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/exchangesync"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

const (
	syncStorage  = "11111111111111111111111111111111"
	syncStorage2 = "22222222222222222222222222222222"
	syncIssuer   = "https://idp.example.invalid/realms/lab"
	syncSubject  = "sub-1"
	syncSubject2 = "sub-2"
	syncGroup    = "/exchange"
)

type kcFake struct {
	mu              sync.Mutex
	enabled         bool
	groups          []string
	delay           time.Duration
	calls           int
	subjectOverride string
}

func newKCFake(t *testing.T, enabled bool, groups ...string) (*kcFake, *httptest.Server) {
	f := &kcFake{enabled: enabled, groups: groups}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		f.mu.Lock()
		f.calls++
		delay := f.delay
		enabled := f.enabled
		subjectOverride := f.subjectOverride
		groups := append([]string(nil), f.groups...)
		f.mu.Unlock()
		if delay > 0 {
			time.Sleep(delay)
		}
		path := r.URL.Path
		if strings.HasSuffix(path, "/groups") {
			first, _ := strconv.Atoi(r.URL.Query().Get("first"))
			max, _ := strconv.Atoi(r.URL.Query().Get("max"))
			if max <= 0 || max > 100 {
				max = 100
			}
			end := first + max
			if first > len(groups) {
				first = len(groups)
			}
			if end > len(groups) {
				end = len(groups)
			}
			out := []map[string]any{}
			for _, p := range groups[first:end] {
				out = append(out, map[string]any{"id": p, "name": strings.TrimPrefix(p, "/"), "path": p})
			}
			_ = json.NewEncoder(w).Encode(out)
			return
		}
		id := path[strings.LastIndex(path, "/")+1:]
		if subjectOverride != "" {
			id = subjectOverride
		}
		_ = json.NewEncoder(w).Encode(map[string]any{"id": id, "username": "ignored-user", "email": "ignored@example.invalid", "enabled": enabled})
	}))
	t.Cleanup(srv.Close)
	return f, srv
}

func (f *kcFake) set(enabled bool, groups ...string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.enabled, f.groups = enabled, groups
}

func (f *kcFake) count() int {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.calls
}

func syncConfig(adminURL, storage, subject, group string) exchangesync.Config {
	return exchangesync.Config{Enabled: true, Issuer: syncIssuer, Subject: subject, StorageID: storage, Group: group,
		AdminURL: adminURL, Token: "synthetic-token", Timeout: time.Second}
}

func syncBinding(t *testing.T, pg *store.PG, storage, subject, nc string, uid int) *store.ExchangeRecord {
	t.Helper()
	ctx := context.Background()
	u := uuid.New()
	if _, err := pg.EnsureSubject(ctx, u, "sync-"+storage[:6], ""); err != nil {
		t.Fatal(err)
	}
	if _, err := pg.Pool().Exec(ctx, `UPDATE homes SET status='READY', uid=$2, gid=$2 WHERE coder_user_id=$1`, u, uid); err != nil {
		t.Fatal(err)
	}
	active, group := true, true
	rec, err := pg.ImportExchangeBinding(ctx, store.ExchangeImportInput{Issuer: syncIssuer, Subject: subject, StorageID: storage,
		CoderUUID: u.String(), NCUID: nc, PosixUID: uid, Active: &active, GroupPresent: &group}, uuid.New(), time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	// Each imported member has an independent, stable PVC throughout identity changes.
	pvc := uuid.NewString()
	ready, err := pg.RecordExchangeObservation(ctx, store.ExchangeObservation{StorageID: storage, CoderUUID: u.String(), Namespace: rec.Namespace,
		Claim: rec.Claim, PosixUID: uid, CapacityBytes: store.ExchangeCapacityBytes, Generation: 1,
		PVCUID: pvc, VolumeHandle: "pvc-" + pvc}, time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	return ready
}

func newSyncPG(t *testing.T) *store.PG {
	t.Helper()
	pg := testdb.Open(t)
	return pg
}

func TestR50ExchangeSyncDisabledAndBindingBoundary(t *testing.T) {
	pg := newSyncPG(t)
	storage := "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	rec := syncBinding(t, pg, storage, "sub-disabled", "nc-disabled", 31001)
	fake, srv := newKCFake(t, false, syncGroup)
	cfg := syncConfig(srv.URL+"/admin/realms/lab", storage, "sub-disabled", syncGroup)
	cfg.Enabled = false
	st, err := exchangesync.New(cfg).Sync(context.Background(), nil)
	if err != nil || st.Status != "disabled" || st.Executed || fake.count() != 0 {
		t.Fatalf("disabled sync acted: %+v %v calls=%d", st, err, fake.count())
	}
	// Wrong configured storage is a binding mismatch and must not contact or write.
	bad := syncConfig(srv.URL+"/admin/realms/lab", syncStorage2, "sub-disabled", syncGroup)
	st, err = exchangesync.New(bad).Sync(context.Background(), pg)
	if err == nil || st.Status != "blocked" || st.Reason != "binding_not_found" || fake.count() != 0 {
		t.Fatalf("binding mismatch: %+v %v calls=%d", st, err, fake.count())
	}
	after, _ := pg.GetExchangeRecordByStorageID(context.Background(), storage)
	if after.Generation != rec.Generation || after.Phase != "ready" {
		t.Fatalf("mismatch changed record: %+v", after)
	}
}

func TestR50ExchangeSyncAccountDisablePaginationReplayAndReenable(t *testing.T) {
	pg := newSyncPG(t)
	rec := syncBinding(t, pg, syncStorage, syncSubject, "nc-1", 31011)
	other := syncBinding(t, pg, syncStorage2, syncSubject2, "nc-2", 31012)
	// Target group is on page 2 (100 preceding groups).
	groups := make([]string, 0, 101)
	for i := 0; i < 100; i++ {
		groups = append(groups, "/other-"+strconv.Itoa(i))
	}
	groups = append(groups, syncGroup)
	fake, srv := newKCFake(t, false, groups...)
	cfg := syncConfig(srv.URL+"/admin/realms/lab", syncStorage, syncSubject, syncGroup)
	st, err := exchangesync.New(cfg).Sync(context.Background(), pg)
	if err != nil {
		t.Fatal(err)
	}
	if st.Status != "synced" || !st.Executed || !st.ReadbackConfirmed || st.GenerationBefore != 1 || st.GenerationAfter != 2 ||
		st.IdentityActive || !st.GroupPresent || !st.Revocation.FullAccountDisabled || st.Revocation.Scope != "full_account" || st.Reason != "account_disabled" {
		t.Fatalf("account disable state: %+v", st)
	}
	if fake.count() < 3 {
		t.Fatalf("expected user + group page pagination, calls=%d", fake.count())
	}
	// Replay the same event: no generation bump.
	st, err = exchangesync.New(cfg).Sync(context.Background(), pg)
	if err != nil || st.Status != "unchanged" || st.GenerationAfter != 2 {
		t.Fatalf("replay: %+v %v", st, err)
	}
	otherAfter, _ := pg.GetExchangeRecordByStorageID(context.Background(), syncStorage2)
	if otherAfter.Generation != other.Generation || !otherAfter.ReadyForUse() ||
		otherAfter.PVCUID != other.PVCUID || otherAfter.PVCUID == rec.PVCUID {
		t.Fatalf("other account changed: %+v", otherAfter)
	}
	// Re-enable Keycloak while still revoked: must not restore ready.
	fake.set(true, syncGroup)
	st, err = exchangesync.New(cfg).Sync(context.Background(), pg)
	if err != nil {
		t.Fatal(err)
	}
	if st.GenerationAfter != 3 || st.Phase != "revoked" || !st.BindingEnabled || st.Reason != "reactivation_requires_restore" {
		t.Fatalf("reenable restored: %+v", st)
	}
	// Explicit restore is a separate authority; sync alone never calls it.
	if _, err := pg.RestoreExchange(context.Background(), syncStorage, uuid.New(), time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	st, err = exchangesync.New(cfg).Sync(context.Background(), pg)
	if err != nil || st.GenerationAfter != 4 || st.Phase != "pending" {
		t.Fatalf("post restore sync: %+v %v", st, err)
	}
	// Old expected generation must not alter the current record.
	old := int64(1)
	if _, err := pg.SyncExchangeStatus(context.Background(), syncStorage, true, true, &old, uuid.New(), time.Now().UTC()); err == nil {
		t.Fatal("stale generation accepted")
	}
	_ = rec
}

func TestR50ExchangeSyncGroupRemovedAndManualRevoke(t *testing.T) {
	pg := newSyncPG(t)
	storage := "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
	rec := syncBinding(t, pg, storage, "sub-b", "nc-b", 31021)
	fake, srv := newKCFake(t, true) // no exchange group
	cfg := syncConfig(srv.URL+"/admin/realms/lab", storage, "sub-b", syncGroup)
	st, err := exchangesync.New(cfg).Sync(context.Background(), pg)
	if err != nil {
		t.Fatal(err)
	}
	if st.IdentityActive != true || st.GroupPresent || st.Revocation.Scope != "group" || st.Revocation.GroupRemoved != true || st.Revocation.FullAccountDisabled || st.Phase != "revoked" || st.GenerationAfter != 2 {
		t.Fatalf("group removed state: %+v", st)
	}
	// Restore the identity/group, then manual revoke remains an independent fact.
	fake.set(true, syncGroup)
	if _, err := pg.RestoreExchange(context.Background(), storage, uuid.New(), time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if _, err := pg.RevokeExchange(context.Background(), storage, uuid.New(), time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	manual, _ := pg.GetExchangeRecordByStorageID(context.Background(), storage)
	if !manual.ManualRevoked {
		t.Fatal("manual revoke missing")
	}
	st, err = exchangesync.New(cfg).Sync(context.Background(), pg)
	if err != nil {
		t.Fatal(err)
	}
	if !st.ManualRevoked || st.BindingEnabled || st.Phase != "revoked" || st.Reason != "manual_revoked" || st.Revocation.Scope != "manual" {
		t.Fatalf("manual revoke state: %+v", st)
	}
	// Re-enabling must not restore; explicit restore returns to pending only.
	if _, err := pg.RestoreExchange(context.Background(), storage, uuid.New(), time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	restored, _ := pg.GetExchangeRecordByStorageID(context.Background(), storage)
	if restored.Phase != "pending" || restored.Enabled != true || restored.ManualRevoked {
		t.Fatalf("restore: %+v", restored)
	}
	_ = rec
}

func TestR50ExchangeSyncTimeoutRetryConcurrentAndSubjectMismatch(t *testing.T) {
	pg := newSyncPG(t)
	storage := "cccccccccccccccccccccccccccccccc"
	if _, err := pg.EnsureSubject(context.Background(), uuid.New(), "x", ""); err != nil {
		t.Fatal(err)
	}
	_ = syncBinding(t, pg, storage, "sub-c", "nc-c", 31031)
	fake, srv := newKCFake(t, false, syncGroup)
	fake.mu.Lock()
	fake.delay = 150 * time.Millisecond
	fake.mu.Unlock()
	cfg := syncConfig(srv.URL+"/admin/realms/lab", storage, "sub-c", syncGroup)
	cfg.Timeout = 30 * time.Millisecond
	st, err := exchangesync.New(cfg).Sync(context.Background(), pg)
	if err == nil || st.Status != "blocked" || !st.Retryable || st.Reason != "keycloak_unavailable" {
		t.Fatalf("timeout: %+v %v", st, err)
	}
	after, _ := pg.GetExchangeRecordByStorageID(context.Background(), storage)
	if after.Generation != 1 || after.Phase != "ready" {
		t.Fatalf("timeout changed record: %+v", after)
	}
	// A retry after the service returns is applied once, idempotently.
	fake.mu.Lock()
	fake.delay = 0
	fake.mu.Unlock()
	st, err = exchangesync.New(cfg).Sync(context.Background(), pg)
	if err != nil || st.GenerationAfter != 2 || st.Phase != "revoked" {
		t.Fatalf("retry: %+v %v", st, err)
	}
	// Two concurrent deliveries must not create extra generations.
	storage2 := "dddddddddddddddddddddddddddddddd"
	if _, err := pg.EnsureSubject(context.Background(), uuid.New(), "y", ""); err != nil {
		t.Fatal(err)
	}
	_ = syncBinding(t, pg, storage2, "sub-d", "nc-d", 31041)
	cfg2 := syncConfig(srv.URL+"/admin/realms/lab", storage2, "sub-d", syncGroup)
	fake.set(false, syncGroup)
	start := make(chan struct{})
	var wg sync.WaitGroup
	errs := make(chan error, 2)
	for i := 0; i < 2; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			<-start
			_, err := exchangesync.New(cfg2).Sync(context.Background(), pg)
			if err != nil {
				errs <- err
			}
		}()
	}
	close(start)
	wg.Wait()
	close(errs)
	for err := range errs {
		t.Logf("concurrent result: %v", err)
	}
	conc, _ := pg.GetExchangeRecordByStorageID(context.Background(), storage2)
	if conc.Generation != 2 || conc.Phase != "revoked" || conc.Enabled {
		t.Fatalf("concurrent final: %+v", conc)
	}
	// Keycloak returning a different id is not a username/email fallback.
	fake.subjectOverride = "not-the-subject"
	fake.set(true, syncGroup)
	st, err = exchangesync.New(cfg).Sync(context.Background(), pg)
	if err == nil || st.Reason != "subject_mismatch" {
		t.Fatalf("subject mismatch: %+v %v", st, err)
	}
}

func TestR50ExchangeSyncUsesPolicyHTTPAndSwitch(t *testing.T) {
	pg := newSyncPG(t)
	rec := syncBinding(t, pg, syncStorage, syncSubject, "nc-http", 31071)
	fake, srv := newKCFake(t, false, syncGroup)
	s := &httpapi.Server{Store: pg, Tokens: map[string]string{"sync-token": "exchange-sync"}, ExchangeEnabled: true,
		Logger: slog.New(slog.NewTextHandler(io.Discard, nil)), Now: func() time.Time { return time.Now().UTC() }}
	policy := httptest.NewServer(s.InternalHandler())
	defer policy.Close()
	cfg := syncConfig(srv.URL+"/admin/realms/lab", syncStorage, syncSubject, syncGroup)
	backend := &exchangesync.PolicyHTTP{BaseURL: policy.URL, Token: "sync-token"}
	st, err := exchangesync.New(cfg).SyncBackend(context.Background(), backend)
	if err != nil || st.Status != "synced" || st.GenerationAfter != 2 {
		t.Fatalf("policy http sync: %+v %v", st, err)
	}
	// With the Policy pilot switch off, the existing status route refuses the
	// write; the HTTP caller reports blocked and the record stays unchanged.
	s.ExchangeEnabled = false
	fake.set(true, syncGroup)
	st, err = exchangesync.New(cfg).SyncBackend(context.Background(), backend)
	if err == nil || st.Status != "blocked" {
		t.Fatalf("disabled policy accepted write: %+v %v", st, err)
	}
	after, _ := pg.GetExchangeRecordByStorageID(context.Background(), syncStorage)
	if after.Generation != 2 || after.Phase != "revoked" || after.IdentityActive {
		t.Fatalf("switch-off changed record: %+v", after)
	}
	// Unreachable Policy is retryable and also leaves the record untouched.
	closed := &exchangesync.PolicyHTTP{BaseURL: "http://127.0.0.1:1", Token: "sync-token", Client: &http.Client{Timeout: 20 * time.Millisecond}}
	s.ExchangeEnabled = true
	st, err = exchangesync.New(cfg).SyncBackend(context.Background(), closed)
	if err == nil || st.Status != "blocked" || !st.Retryable {
		t.Fatalf("unreachable policy: %+v %v", st, err)
	}
	_ = rec
}
