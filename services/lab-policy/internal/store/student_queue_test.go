package store_test

import (
	"context"
	"fmt"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/store"
)

// Exercise the same claim, lease and report path as the production consumer.
// Only advance due times in the isolated DB. Do not wait for a cron interval.
func TestStudentQueuePriority(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	check := func(err error) {
		t.Helper()
		if err != nil {
			t.Fatal(err)
		}
	}
	actor := uuid.New()
	check(st.BootstrapAdmin(ctx, actor, "queue-admin"))
	var seq int
	add := func() store.Registration {
		t.Helper()
		seq++
		m, err := st.NewRegistration(ctx, store.Registration{
			RequestID: uuid.New(), Username: fmt.Sprintf("q%04d", seq), Role: "student", Profile: "starter", Actor: actor,
			Access: store.StudentOptions{Advisors: []string{strings.Repeat("c", 64)}},
		})
		check(err)
		m.IDP = uuid.New()
		check(st.RecordDirectoryID(ctx, m.RequestID, m.IDP))
		check(st.ActivateRegistration(ctx, m, actor))
		return m
	}
	claim := func() *store.ServiceJob {
		t.Helper()
		j, err := st.ClaimStudent(ctx, nil, "")
		check(err)
		if j == nil {
			t.Fatal("queue unexpectedly empty")
		}
		return j
	}
	report := func(j *store.ServiceJob, stage string) {
		t.Helper()
		l := store.ServiceLease{ID: j.ID, Lease: j.Lease, Revision: j.Revision}
		closed := stage == "graduated"
		check(st.ReportServices(ctx, store.ServiceReport{ServiceLease: l, Stage: stage, Idle: true, PapersClear: true,
			IdentityClosed: closed, MountsClosed: closed, DataRetained: closed}))
	}
	// Two full consumer rounds of passive waits have come due.
	var oldest uuid.UUID
	for i := 0; i < 24; i++ {
		add()
		j := claim()
		if i == 0 {
			oldest = j.ID
		}
		report(j, []string{"cloud", "teacher"}[i%2])
	}
	_, err := st.Pool().Exec(ctx, `UPDATE student_services SET next_check=now()-interval '1 minute'`)
	check(err)
	opened := add()
	graduating := add()
	check(st.EditServices(ctx, graduating.RequestID, actor, 1, graduating.Username, "graduate", nil))
	var order []string
	var checkAt, finishAt, openAt int
	for i := 1; i <= 27; i++ {
		j := claim()
		order = append(order, j.Stage)
		switch {
		case j.ID == graduating.RequestID && j.Stage == "checking":
			checkAt = i
			report(j, "retiring")
		case j.ID == graduating.RequestID && j.Stage == "retiring":
			finishAt = i
			report(j, "graduated")
		case j.ID == opened.RequestID && j.Stage == "queued":
			openAt = i
			report(j, "cloud")
		default:
			report(j, j.Stage)
		}
	}
	t.Logf("check %d, finish %d, new account %d", checkAt, finishAt, openAt)
	if checkAt != 1 || finishAt != 2 || openAt != 3 {
		t.Fatalf("a cohort blocked active service changes: %v", order)
	}
	// An old passive check eventually outranks new registrations, even under
	// sustained load. A new registration still precedes recent passive waits.
	_, err = st.Pool().Exec(ctx, `UPDATE student_services SET next_check=now()-interval '5 minutes' WHERE id=$1`, oldest)
	check(err)
	add()
	due := claim()
	if due.ID != oldest {
		t.Fatal("older passive wait starved")
	}
	if j := claim(); j.ID == due.ID || j.Stage != "queued" {
		t.Fatal("claimed the same lease twice or skipped an active request")
	}
	if j, err := st.ClaimStudent(ctx, nil, ""); err != nil || j != nil {
		t.Fatal("future or leased work claimed early", err)
	}
}

func TestStudentIntakeBatch(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	actor := uuid.New()
	if err := st.BootstrapAdmin(ctx, actor, "batch-admin"); err != nil {
		t.Fatal(err)
	}
	_, err := st.Pool().Exec(ctx, `WITH registered AS (
        INSERT INTO member_registrations (request_id,binding,username,display_name,academic_role,profile,actor_id,idp_id,activated_at)
        SELECT gen_random_uuid(),gen_random_uuid(),'q'||i,'','student','starter',$1,gen_random_uuid(),now() FROM generate_series(1,5000) AS n(i)
        RETURNING request_id,username,idp_id)
        INSERT INTO student_services(id,username,idp_id,actor_id,settings,stage,next_check)
        SELECT request_id,username,idp_id,$1,'{}'::jsonb,CASE WHEN username='q5000' THEN 'queued' ELSE 'cloud' END,
          CASE WHEN username='q5000' THEN now() ELSE now()-interval '30 seconds' END FROM registered`, actor)
	if err != nil {
		t.Fatal(err)
	}
	if _, err = st.Pool().Exec(ctx, "ANALYZE member_registrations; ANALYZE student_services"); err != nil {
		t.Fatal(err)
	}
	// One real consumer batch. Leave the first lease outstanding so every
	// subsequent pick must skip it, including repeated prepared statements.
	seen := map[uuid.UUID]bool{}
	started := time.Now()
	var first time.Duration
	for i := 0; i < 12; i++ {
		j, err := st.ClaimStudent(ctx, nil, "")
		if err != nil || j == nil {
			t.Fatal(err)
		}
		if seen[j.ID] || j.Lease == uuid.Nil {
			t.Fatal("duplicate or missing lease")
		}
		seen[j.ID] = true
		if i == 0 {
			if j.Username != "q5000" {
				t.Errorf("wanted q5000 first got %s", j.Username)
			}
			first = time.Since(started)
		}
	}
	t.Logf("5,000 due records, first claim %s, 12 claims %s", first, time.Since(started))
}
