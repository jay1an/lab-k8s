package httpapi_test

import (
	"context"
	"encoding/json"
	"io"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/httpapi"
)

func TestCoordinatorR31NActualDesiredState(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	owners := []uuid.UUID{
		uuid.MustParse("11111111-1111-4111-8111-111111111111"),
		uuid.MustParse("22222222-2222-4222-8222-222222222222"),
		uuid.MustParse("33333333-3333-4333-8333-333333333333"),
	}
	for i, owner := range owners {
		if _, err := e.st.EnsureSubject(ctx, owner, "r31n-"+owner.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
		readyHome(t, e.st, owner)
		homeGiB := int64(1)
		if i == 1 {
			homeGiB = 100
		}
		if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET hard_limit_bytes=$2 WHERE coder_user_id=$1`, owner, homeGiB<<30); err != nil {
			t.Fatal(err)
		}
		if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET cpu_millicores=4000,memory_bytes=17179869184,max_workspaces=2 WHERE coder_user_id=$1`, owner); err != nil {
			t.Fatal(err)
		}
	}
	srv := &httpapi.Server{Store: e.st, Tokens: map[string]string{runtimeToken: "runtime"},
		PublicVolumeClaims:   map[uuid.UUID][]string{owners[0]: {"models", "datasets"}, owners[1]: {"models", "datasets"}},
		ProvisionerNamespace: "synthetic-coder", ProvisionerSA: "coder", CoderNamespace: "synthetic-coder", CoderServicePort: 3000,
		Logger: slog.New(slog.NewTextHandler(io.Discard, nil)), Now: func() time.Time { return e.now }}
	server := httptest.NewServer(srv.InternalHandler())
	defer server.Close()
	req, _ := http.NewRequest(http.MethodGet, server.URL+"/internal/v1/runtime/desired-state", nil)
	req.Header.Set("Authorization", "Bearer "+runtimeToken)
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(resp.Body)
	if err != nil {
		t.Fatal(err)
	}
	if resp.StatusCode != 200 {
		t.Fatalf("actual desired state HTTP %d", resp.StatusCode)
	}
	var got struct {
		Users []struct {
			UserID uuid.UUID `json:"user_id"`
			Claims []string  `json:"public_volume_claims"`
		} `json:"users"`
	}
	if err := json.Unmarshal(raw, &got); err != nil {
		t.Fatal(err)
	}
	seen := map[uuid.UUID][]string{}
	for _, u := range got.Users {
		seen[u.UserID] = u.Claims
	}
	for i, owner := range owners {
		claims, exists := seen[owner]
		if !exists || claims == nil {
			t.Fatalf("missing explicit public approval for owner %s", owner)
		}
		want := 2
		if i == 2 {
			want = 0
		}
		if len(claims) != want {
			t.Fatalf("owner %s approval %v, want count %d", owner, claims, want)
		}
	}
	if err := os.WriteFile(filepath.Join(os.Getenv("R31_OUTPUT"), "actual-desired.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
}
