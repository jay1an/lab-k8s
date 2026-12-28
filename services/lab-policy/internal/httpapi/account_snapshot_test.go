package httpapi_test

import (
	"context"
	"encoding/json"
	"fmt"
	"testing"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
)

// Keep the total at two cards, moving one from a temporary approval into
// the base budget. A reader can see either version, never one or three.
func TestAccountViewsDuringGrantChange(t *testing.T) {
	// Hold a relation touched by each reader. The legacy handlers queried the
	// budget before homes and queried grants before reservation usage.
	for _, tc := range []struct{ name, barrier string }{
		{"me", "homes"}, {"admin", "homes"}, {"gpu", "reservations"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			e := newEnv(t)
			owner, memberToken, adminToken := oneBaseOneTemporary(t, e)
			token, path := memberToken, "me"
			switch tc.name {
			case "admin":
				token, path = adminToken, "admin/users/"+owner.String()
			case "gpu":
				path = "me/gpu-authorizations"
			}
			read := func(stage string) {
				t.Helper()
				status, body := e.userDo(t, "GET", "/api/v2/lab/platform/"+path, token, nil)
				if status != 200 {
					t.Fatalf("%s: %d %s", path, status, body)
				}
				base, extra := readCards(t, tc.name, body)
				t.Logf("%s: base=%d extra=%d", stage, base, extra)
				if base+extra != 2 || (stage == "initial" && base != 1) || (stage == "final" && base != 2) {
					t.Errorf("inconsistent %s view: base=%d extra=%d", stage, base, extra)
				}
			}

			read("initial")
			ctx, cancel := context.WithTimeout(t.Context(), 8*time.Second)
			defer cancel()
			tx, err := e.st.Pool().Begin(ctx)
			if err != nil {
				t.Fatal(err)
			}
			if _, err = tx.Exec(ctx, "LOCK TABLE "+pgx.Identifier{tc.barrier}.Sanitize()+" IN ACCESS EXCLUSIVE MODE"); err != nil {
				tx.Rollback(ctx)
				t.Fatal(err)
			}
			done := make(chan error, 1)
			go func() { done <- replaceGrantWhenReading(ctx, tx, owner, e.now) }()
			read("concurrent")
			if err := <-done; err != nil {
				t.Fatal(err)
			}
			read("final")
		})
	}
}

func oneBaseOneTemporary(t *testing.T, e *env) (uuid.UUID, string, string) {
	t.Helper()
	owner, admin := uuid.New(), uuid.New()
	ctx := t.Context()
	if err := e.st.BootstrapAdmin(ctx, admin, "snapshot-admin"); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.EnsureSubject(ctx, owner, "snapshot-member", ""); err != nil {
		t.Fatal(err)
	}
	memberToken := e.login(t, coder.User{ID: owner, Username: "snapshot-member", Status: "active"})
	adminToken := e.login(t, coder.User{ID: admin, Username: "snapshot-admin", Status: "active"})
	if _, err := e.st.Pool().Exec(ctx, "UPDATE budgets SET gpu_standard=1 WHERE coder_user_id=$1", owner); err != nil {
		t.Fatal(err)
	}
	prefix := "/api/v2/lab/platform/"
	code, body := e.userDo(t, "POST", prefix+"requests", memberToken, map[string]any{
		"pool": "gpu-standard", "gpu_tier": "standard", "gpu_scope": "tier_extra", "gpu_count": 1,
		"duration_seconds": 3600, "reason": "test snapshot"})
	var request struct{ ID uuid.UUID }
	if code != 201 || json.Unmarshal(body, &request) != nil {
		t.Fatalf("request: %d %s", code, body)
	}
	code, body = e.userDo(t, "POST", prefix+"admin/requests/"+request.ID.String()+"/approve", adminToken, map[string]any{
		"gpu_count": 1, "reason": "test snapshot", "valid_from": e.now.Format(time.RFC3339), "valid_until": e.now.Add(time.Hour).Format(time.RFC3339)})
	if code != 200 {
		t.Fatalf("approval: %d %s", code, body)
	}

	return owner, memberToken, adminToken
}

func readCards(t *testing.T, route string, raw []byte) (int, int) {
	t.Helper()
	if route == "gpu" {
		var view struct {
			Pools map[string]struct {
				Base  int `json:"base_cards"`
				Extra int `json:"extra_cards"`
			}
		}
		if err := json.Unmarshal(raw, &view); err != nil {
			t.Fatal(err)
		}
		pool := view.Pools["gpu-standard"]
		return pool.Base, pool.Extra
	}
	var view struct {
		Limits httpapi.PublicBudget
		Usage  httpapi.PublicUsageView
		Grants []httpapi.PublicGrant
	}
	if err := json.Unmarshal(raw, &view); err != nil {
		t.Fatal(err)
	}
	if route == "me" {
		view.Limits = view.Usage.Limits
	}
	if view.Limits.GPUStandard == nil || len(view.Grants) != 1 {
		t.Fatal("missing budget or grant")
	}
	extra := 0
	if view.Grants[0].State == model.GrantActive {
		extra = view.Grants[0].Spec.MaxSpec.GPUStandard
	}
	return *view.Limits.GPUStandard, extra
}

// The PostgreSQL lock supplies the ordering, independent of machine speed.
func replaceGrantWhenReading(ctx context.Context, tx pgx.Tx, owner uuid.UUID, now time.Time) error {
	defer tx.Rollback(context.Background())
	for {
		var blocked bool
		err := tx.QueryRow(ctx, `SELECT EXISTS (SELECT FROM pg_locks WHERE NOT granted AND pg_backend_pid()=ANY(pg_blocking_pids(pid)))`).Scan(&blocked)
		if err != nil {
			return fmt.Errorf("wait for reader: %w", err)
		}
		if blocked {
			break
		}
		time.Sleep(time.Millisecond)
	}
	if _, err := tx.Exec(ctx, "UPDATE budgets SET gpu_standard=2 WHERE coder_user_id=$1", owner); err != nil {
		return err
	}
	if _, err := tx.Exec(ctx, "UPDATE grants SET revoked_at=$2 WHERE subject_id=$1", owner, now); err != nil {
		return err
	}
	return tx.Commit(ctx)
}
