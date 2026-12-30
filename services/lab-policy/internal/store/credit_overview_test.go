package store_test

import (
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/credits"
	"lab.internal/lab-policy/internal/store"
)

func TestCreditOverviewMatchesEachStatement(t *testing.T) {
	x := training(t)
	admin, retired := uuid.New(), uuid.New()
	x.check(x.st.BootstrapAdmin(x.ctx, admin, "manager"))
	_, err := x.st.EnsureSubject(x.ctx, retired, "graduate", "")
	x.check(err)
	x.sql("UPDATE subjects SET status='suspended' WHERE coder_user_id=$1", retired)
	x.sql(`INSERT INTO member_registrations(request_id,binding,username,display_name,academic_role,profile,actor_id,idp_id,activated_at)
        VALUES(gen_random_uuid(),gen_random_uuid(),'future-student','新生','student','none',$1,gen_random_uuid(),now()),
        (gen_random_uuid(),gen_random_uuid(),'teacher','导师','teacher','none',$1,gen_random_uuid(),now()),
        (gen_random_uuid(),gen_random_uuid(),'incomplete','未开通','student','none',$1,null,null)`, admin)
	month := credits.Month(x.now)
	x.sql("UPDATE budgets SET gpu_monthly_credits=0 WHERE coder_user_id=$1", x.owner)
	x.check(x.st.AddSimulationCredits(x.ctx, x.owner, admin, store.CreditAddition{ID: uuid.New(), Period: month, Credits: 1, Reason: "test"}, x.now))
	// Two overlapping samples for each of 27 dual-card jobs. The total is
	// 27 * 80 * 2 seconds, independent of the 25-entry detail page limit.
	x.sql(`WITH jobs AS (INSERT INTO gpu_credit_runs
           (source,run_id,owner_id,gpu_type_id,cards,rate_version,points_per_hour,period,opened_at,max_seconds,queue_seconds,closed_at,outcome)
        SELECT 'training',gen_random_uuid(),$1,'tesla-t4-16gb',2,'t4-v1',1,$2,$3::timestamptz,300,5,$3::timestamptz+interval '90 seconds',
            CASE WHEN i=1 THEN 'platform_failure' ELSE 'completed' END FROM generate_series(1,27) i
        RETURNING source,run_id,opened_at AS t)
        INSERT INTO gpu_credit_spans SELECT source,run_id,pod,t+delay,t+duration,t+duration FROM jobs CROSS JOIN
          (VALUES ('a',interval '0 seconds',interval '50 seconds'),('b',interval '30 seconds',interval '80 seconds')) samples(pod,delay,duration)`,
		x.owner, month, x.now.Add(-time.Hour))
	x.sql(`INSERT INTO gpu_credit_runs(source,run_id,owner_id,workspace_id,build_id,gpu_type_id,cards,rate_version,points_per_hour,period,opened_at,max_seconds,queue_seconds)
         VALUES ('workspace',gen_random_uuid(),$1,gen_random_uuid(),gen_random_uuid(),'unknown',1,'unpriced',0,$2,$3,0,0)`, x.owner, month, x.now)
	x.sql(`INSERT INTO gpu_credit_runs(source,run_id,owner_id,gpu_type_id,cards,rate_version,points_per_hour,period,opened_at,max_seconds,queue_seconds)
         VALUES ('training',gen_random_uuid(),$1,'tesla-t4-16gb',1,'t4-v1',1,$2,$3,600,1)`, admin, month, x.now)
	v, err := x.st.GPUCreditOverview(x.ctx, "", x.now)
	x.check(err)
	if len(v.Items) != 3 || len(v.Pending) != 1 || v.Pending[0].Username != "future-student" || v.TrackingSince.IsZero() || !v.Simulated {
		t.Fatal(v)
	}
	for _, row := range v.Items {
		bill, err := x.st.GPUCredits(x.ctx, row.Owner, month, "", x.now)
		x.check(err)
		if row.CreditSummary != bill.CreditSummary {
			t.Fatalf("statement mismatch: %+v %+v", row, bill.CreditSummary)
		}
		switch row.Owner {
		case x.owner:
			if row.Count != 28 || row.TrainingCount != 27 || row.Open != 1 || row.Review != 1 || row.TrainingSeconds != 4320 ||
				row.Waived != 160 || row.Used != 4160 || row.Added != 1 || row.Balance != -560 || len(bill.Items) != 25 {
				t.Fatal(row)
			}
		case admin:
			if !row.Admin || row.Held != 600 || row.Used != 0 || row.Open != 1 {
				t.Fatal(row)
			}
		case retired:
			if row.Status != "suspended" || row.Count != 0 || row.Admin {
				t.Fatal(row)
			}
		default:
			t.Fatal("unexpected account")
		}
	}
}

func TestCreditOverviewKeepsDispatchMonthAndOriginalAllowance(t *testing.T) {
	x := training(t)
	x.now = time.Date(2026, 12, 31, 15, 59, 0, 0, time.UTC)
	x.sql("UPDATE gpu_types SET observed_at=$1", x.now)
	x.queue()
	x.poll("starting")
	x.sql("INSERT INTO gpu_credit_allowances VALUES($1,'2026-12',11), ($1,'2027-01',91)", x.owner)
	x.sql("UPDATE budgets SET gpu_monthly_credits=91 WHERE coder_user_id=$1", x.owner)
	x.now = x.now.Add(2 * time.Minute)
	current, err := x.st.GPUCreditOverview(x.ctx, "", x.now)
	x.check(err)
	past, err := x.st.GPUCreditOverview(x.ctx, "2026-12", x.now)
	x.check(err)
	if len(past.Items) != 1 || past.Items[0].Held != 1800 || past.Items[0].Open != 1 || past.Items[0].Monthly != 11 ||
		len(current.Items) != 1 || current.Items[0].Count != 0 || current.Items[0].Monthly != 91 || len(past.Pending) != 0 {
		t.Fatal(past, current)
	}
}
