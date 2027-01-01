package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/store"
)

func TestR50ExchangeStateReadbackPermissionAndFacts(t *testing.T) {
	e := newEnv(t)
	e.srv.ExchangeEnabled = true
	e.srv.Tokens["sync-token"] = "exchange-sync"
	ctx := context.Background()
	u := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, u, "state-user", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY',uid=31061,gid=31061 WHERE coder_user_id=$1`, u); err != nil {
		t.Fatal(err)
	}
	storage := "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
	active, group := true, true
	rec, err := e.st.ImportExchangeBinding(ctx, store.ExchangeImportInput{Issuer: "https://idp.example.invalid/realms/lab", Subject: "sub-state", StorageID: storage,
		CoderUUID: u.String(), NCUID: "nc-state", PosixUID: 31061, Active: &active, GroupPresent: &group}, uuid.New(), e.now)
	if err != nil {
		t.Fatal(err)
	}
	ready, err := e.st.RecordExchangeObservation(ctx, store.ExchangeObservation{StorageID: storage, CoderUUID: u.String(), Namespace: rec.Namespace, Claim: rec.Claim,
		PosixUID: 31061, CapacityBytes: store.ExchangeCapacityBytes, Generation: 1, PVCUID: "00000000-0000-0000-0000-000000000065", VolumeHandle: "pvc-00000000-0000-0000-0000-000000000065"}, e.now)
	if err != nil {
		t.Fatal(err)
	}
	gen := ready.Generation
	if _, err := e.st.SyncExchangeStatus(ctx, storage, false, true, &gen, uuid.New(), e.now); err != nil {
		t.Fatal(err)
	}
	code, raw := e.serviceDo(t, http.MethodGet, "/internal/v1/storage/exchange/bindings/"+storage, runtimeToken, nil)
	if code != http.StatusOK {
		t.Fatalf("runtime readback: %d %s", code, raw)
	}
	var state struct {
		Generation     int64  `json:"generation"`
		Phase          string `json:"phase"`
		Enabled        bool   `json:"enabled"`
		IdentityActive bool   `json:"identity_active"`
		GroupPresent   bool   `json:"group_present"`
		ManualRevoked  bool   `json:"manual_revoked"`
		Revocation     struct {
			Revoked             bool   `json:"revoked"`
			FullAccountDisabled bool   `json:"full_account_disabled"`
			AccountDisabled     bool   `json:"account_disabled"`
			GroupRemoved        bool   `json:"group_removed"`
			ManualRevoked       bool   `json:"manual_revoked"`
			Scope               string `json:"scope"`
		} `json:"revocation"`
	}
	if err := json.Unmarshal(raw, &state); err != nil {
		t.Fatal(err)
	}
	if state.Generation != 2 || state.Phase != "revoked" || state.Enabled || state.IdentityActive || !state.GroupPresent ||
		!state.Revocation.Revoked || !state.Revocation.FullAccountDisabled || !state.Revocation.AccountDisabled || state.Revocation.GroupRemoved || state.Revocation.ManualRevoked || state.Revocation.Scope != "full_account" {
		t.Fatalf("state facts wrong: %s", raw)
	}
	if code, _ := e.serviceDo(t, http.MethodGet, "/internal/v1/storage/exchange/bindings/"+storage, provisionerToken, nil); code != http.StatusForbidden {
		t.Fatalf("provisioner read state: %d", code)
	}
	if code, _ := e.serviceDo(t, http.MethodGet, "/internal/v1/storage/exchange/bindings/"+storage, "", nil); code != http.StatusUnauthorized {
		t.Fatalf("unauthenticated read state: %d", code)
	}
	// The existing status contract stays strict and does not accept caller-supplied identity.
	bad := map[string]any{"storage_id": storage, "active": true, "group_present": true, "expected_generation": 2, "issuer": "forged", "subject": "forged"}
	if code, _ := e.serviceDo(t, http.MethodPost, "/internal/v1/storage/exchange/status", "sync-token", bad); code != http.StatusBadRequest {
		t.Fatalf("forged identity accepted: %d", code)
	}
}
