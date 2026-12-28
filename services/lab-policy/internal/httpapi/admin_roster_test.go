package httpapi_test

import (
	"encoding/json"
	"fmt"
	"net/url"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/members"
)

// A roster page must not acquire a database connection per user.
// Include unsynced accounts and equal timestamps to exercise the cursor's ID tie-breaker.
func TestAdminRosterReadsOneSnapshotPerPage(t *testing.T) {
	e := newEnv(t)
	e.srv.Members = &members.Directory{}
	ctx := t.Context()
	admin := uuid.New()
	if err := e.st.BootstrapAdmin(ctx, admin, "roster-admin"); err != nil {
		t.Fatal(err)
	}
	session := e.login(t, coder.User{ID: admin, Username: "roster-admin", Status: "active"})
	limits := make(map[uuid.UUID]int64)
	var teacher uuid.UUID
	for i := 0; i < 102; i++ {
		id := uuid.New()
		name := fmt.Sprintf("roster-pupil-%03d", i)
		if _, err := e.st.EnsureSubject(ctx, id, name, ""); err != nil {
			t.Fatal(err)
		}
		limits[id] = int64(10+i) << 30
		if _, err := e.st.Pool().Exec(ctx, "UPDATE homes SET hard_limit_bytes=$2 WHERE coder_user_id=$1", id, limits[id]); err != nil {
			t.Fatal(err)
		}
		if i == 0 {
			teacher = id
			_, err := e.st.Pool().Exec(ctx, `INSERT INTO member_registrations(
                request_id,binding,username,display_name,academic_role,profile,actor_id,idp_id,coder_user_id,activated_at,linked_at)
                VALUES(gen_random_uuid(),gen_random_uuid(),$1,'Roster Teacher','teacher','none',$2,gen_random_uuid(),$3,now(),now())`, name, admin, id)
			if err != nil {
				t.Fatal(err)
			}
		}
	}
	if _, err := e.st.Pool().Exec(ctx, "UPDATE subjects SET created_at=$1", e.now); err != nil {
		t.Fatal(err)
	}
	type user struct {
		Subject httpapi.PublicSubject `json:"subject"`
		Home    httpapi.PublicHome    `json:"home"`
	}
	type page struct {
		Items []user `json:"items"`
		Next  string `json:"next_cursor"`
	}
	read := func(params string) (page, int64) {
		t.Helper()
		before := e.st.Pool().Stat().AcquireCount()
		status, body := e.userDo(t, "GET", "/api/v2/lab/platform/admin/users?"+params, session, nil)
		count := e.st.Pool().Stat().AcquireCount() - before
		var result page
		if status != 200 || json.Unmarshal(body, &result) != nil {
			t.Fatalf("list status %d: %s", status, body)
		}
		return result, count
	}
	only, single := read("q=roster-admin&limit=1")
	if len(only.Items) != 1 || !only.Items[0].Subject.IsAdmin || only.Items[0].Subject.CoderUserID != admin {
		t.Fatal("admin projection")
	}
	first, many := read("q=roster-pupil-&limit=100")
	if len(first.Items) != 100 || first.Next == "" {
		t.Fatalf("first page %d", len(first.Items))
	}
	next, _ := read("q=roster-pupil-&limit=100&cursor=" + url.QueryEscape(first.Next))
	if len(next.Items) != 2 || next.Next != "" {
		t.Fatalf("last page %d", len(next.Items))
	}
	for _, r := range append(first.Items, next.Items...) {
		id := r.Subject.CoderUserID
		if r.Subject.IsAdmin || id != r.Home.CoderUserID || r.Home.Quota.HardLimitBytes == nil || *r.Home.Quota.HardLimitBytes != limits[id] {
			t.Fatal("incorrect owner, duplicate or misassigned quota")
		}
		want := ""
		if id == teacher {
			want = "teacher"
		}
		if r.Subject.AcademicRole != want {
			t.Fatalf("role %q, want %q", r.Subject.AcademicRole, want)
		}
		delete(limits, id)
	}
	if len(limits) != 0 {
		t.Fatal("incomplete roster")
	}
	t.Logf("SQL pool acquisitions including authentication: 1 result %d, 100 results %d", single, many)
	if many > single {
		t.Fatalf("per-user queries on roster page: single=%d, page=%d", single, many)
	}

	// A disabled directory cannot display an old registration role.
	e.srv.Members = nil
	disabled, _ := read("q=roster-pupil-000")
	if len(disabled.Items) != 1 || disabled.Items[0].Subject.AcademicRole != "" {
		t.Fatal("registration label survived disabled directory")
	}
}
