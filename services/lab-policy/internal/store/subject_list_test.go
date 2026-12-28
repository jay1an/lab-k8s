package store_test

import (
	"errors"
	"reflect"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/store"
)

func TestRosterAndDetailReadTheSameAccount(t *testing.T) {
	st := newStore(t)
	ctx := t.Context()
	id := uuid.New()
	if _, err := st.EnsureSubject(ctx, id, "reader", "Unique display"); err != nil {
		t.Fatal(err)
	}
	if err := st.BootstrapAdmin(ctx, id, "reader"); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, `UPDATE homes SET requested_bytes=$2, last_error_code='test',last_error_msg='failed',
        last_error_at=now(),last_error_retryable=true WHERE coder_user_id=$1`, id, int64(20)<<30); err != nil {
		t.Fatal(err)
	}
	account, err := st.GetAccount(ctx, id)
	if err != nil {
		t.Fatal(err)
	}
	home, err := st.GetHome(ctx, id)
	if err != nil {
		t.Fatal(err)
	}
	user, err := st.GetSubject(ctx, id)
	if err != nil {
		t.Fatal(err)
	}
	filter := store.SubjectFilter{Query: "Unique display", Tier: &user.Tier, Status: &user.Status}
	reader := singleConnection(t, st)
	rows, next, err := reader.ListSubjects(ctx, filter)
	if err != nil || len(rows) != 1 || next != "" {
		t.Fatalf("detail query: %d %q %v", len(rows), next, err)
	}
	row := rows[0]
	if !row.Subject.IsAdmin || !reflect.DeepEqual(row.Subject, *user) || !reflect.DeepEqual(row.Account, *account) ||
		!reflect.DeepEqual(row.Home, *home) || !row.Home.LastErrorRetry {
		t.Fatal("roster and detail disagree")
	}
	filter.Cursor = "invalid"
	if _, _, err = reader.ListSubjects(ctx, filter); err == nil {
		t.Fatal("invalid cursor accepted")
	}
}

// The look-ahead record establishes only whether more results exist. The second
// page must report the same missing-home error as the original detail path.
func TestRosterMissingHomeNeverSilentlyOmitsAnAccount(t *testing.T) {
	st := newStore(t)
	ctx := t.Context()
	owner := uuid.New()
	for _, id := range []uuid.UUID{owner, uuid.New()} {
		if _, err := st.EnsureSubject(ctx, id, "case-"+id.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
	}
	if _, err := st.Pool().Exec(ctx, "UPDATE subjects SET created_at=$2 WHERE coder_user_id=$1", owner, time.Unix(1, 0)); err != nil {
		t.Fatal(err)
	}
	if _, err := st.Pool().Exec(ctx, "DELETE FROM homes WHERE coder_user_id=$1", owner); err != nil {
		t.Fatal(err)
	}
	filter := store.SubjectFilter{ListFilter: store.ListFilter{Limit: 1}}
	rows, next, err := st.ListSubjects(ctx, filter)
	if err != nil || next == "" || len(rows) != 1 || rows[0].Subject.CoderUserID == owner {
		t.Fatalf("page 1: %d %q %v", len(rows), next, err)
	}
	filter.Cursor = next
	rows, next, err = st.ListSubjects(ctx, filter)
	if !errors.Is(err, store.ErrNotFound) || next != "" || len(rows) != 0 {
		t.Fatalf("missing home: %v", err)
	}
}

// Session refresh, delegation and reads must never disagree about a role.
// The old flag can be stale in either direction on an upgraded database.
func TestEnsureSubjectUsesCurrentAdminMembership(t *testing.T) {
	st := newStore(t)
	ctx := t.Context()
	owner := uuid.New()
	if _, err := st.EnsureSubject(ctx, owner, "member", "Display name"); err != nil {
		t.Fatal(err)
	}
	for _, enabled := range []bool{true, false} {
		if enabled {
			if err := st.BootstrapAdmin(ctx, owner, "member"); err != nil {
				t.Fatal(err)
			}
		} else {
			if err := st.RevokeAdmin(ctx, owner, owner); err != nil {
				t.Fatal(err)
			}
		}
		if _, err := st.Pool().Exec(ctx, `UPDATE subjects SET is_admin=$2 WHERE coder_user_id=$1`, owner, !enabled); err != nil {
			t.Fatal(err)
		}
		session, err := st.EnsureSubject(ctx, owner, "member", "")
		if err != nil {
			t.Fatal(err)
		}
		saved, err := st.GetSubject(ctx, owner)
		if err != nil {
			t.Fatal(err)
		}
		allowed, err := st.IsAdmin(ctx, owner)
		if err != nil {
			t.Fatal(err)
		}
		if session.IsAdmin != enabled || saved.IsAdmin != enabled || allowed != enabled || session.DisplayName != "Display name" {
			t.Errorf("membership=%t session=%t detail=%t permission=%t name=%q", enabled, session.IsAdmin, saved.IsAdmin, allowed, session.DisplayName)
		}
	}
}
