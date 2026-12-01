package httpapi_test

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/httpapi"
)

func TestR31NBulkDesiredPublicClaimsFromServerConfig(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	approved, plain := uuid.New(), uuid.New()
	for _, u := range []uuid.UUID{approved, plain} {
		if _, err := e.st.EnsureSubject(ctx, u, "r31n-"+u.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
	}
	srv := &httpapi.Server{Store: e.st,
		Tokens:             map[string]string{runtimeToken: "runtime"},
		PublicVolumeClaims: map[uuid.UUID][]string{approved: {"models", "datasets"}},
		Logger:             slog.New(slog.NewTextHandler(io.Discard, nil)), Now: func() time.Time { return e.now }}
	ts := httptest.NewServer(srv.InternalHandler())
	defer ts.Close()
	req, _ := http.NewRequest("GET", ts.URL+"/internal/v1/runtime/desired-state", nil)
	req.Header.Set("Authorization", "Bearer "+runtimeToken)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		t.Fatalf("status %d", resp.StatusCode)
	}
	var ds struct {
		Users []struct {
			UserID uuid.UUID `json:"user_id"`
			Claims []string  `json:"public_volume_claims"`
		} `json:"users"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&ds); err != nil {
		t.Fatal(err)
	}
	seen := map[uuid.UUID][]string{}
	for _, u := range ds.Users {
		seen[u.UserID] = u.Claims
	}
	if len(seen[approved]) != 2 || seen[approved][0] != "models" || seen[approved][1] != "datasets" {
		t.Fatalf("approved claims: %v", seen[approved])
	}
	if seen[plain] == nil || len(seen[plain]) != 0 {
		t.Fatalf("unapproved claims: %v", seen[plain])
	}
}
