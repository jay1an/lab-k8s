package store_test

import (
	"context"
	"testing"
	"time"
)

// The operator holds the exclusive key for the duration of a Runtime switch.
// Other schemas (including parallel tests) must remain independent.
func (x *trainingTest) holdDispatch() func() {
	x.Helper()
	tx, err := x.st.Pool().Begin(x.ctx)
	x.check(err)
	x.Cleanup(func() { _ = tx.Rollback(context.Background()) })
	_, err = tx.Exec(x.ctx, `SELECT pg_advisory_xact_lock(
		'training_jobs'::regclass::oid::int, hashtext('lab-policy/training-dispatch'))`)
	x.check(err)
	return func() { x.check(tx.Rollback(context.Background())) }
}

func TestTrainingDispatchGuard(t *testing.T) {
	for _, phase := range []string{"prepare", "train"} {
		t.Run(phase, func(t *testing.T) {
			x := training(t)
			status := "preparing"
			if phase == "train" {
				x.queue()
				status = "starting"
			}
			release := x.holdDispatch()
			ctx, cancel := context.WithTimeout(x.ctx, 5*time.Second)
			defer cancel()
			x.ctx = ctx
			if phase == "prepare" {
				x.submit()
			}
			x.poll("")
			x.balance(0, 0, 1)
			p, err := x.st.TrainingPlan(x.ctx, x.id, x.scope, x.now)
			x.check(err)
			if p.Phase != "" || p.Deadline != nil || p.StartedAt != nil {
				x.Fatal("a waiting task consumed its runtime during maintenance")
			}
			release()
			x.poll(status)
			if phase == "prepare" {
				x.balance(500, 0, 1)
			} else {
				x.balance(1000, 1, 0)
			}
		})
	}
}

func TestTrainingDispatchGuardAllowsCancellationAndCleanup(t *testing.T) {
	x := training(t)
	x.queue()
	x.poll("starting")
	r := x.bind("train")
	x.holdDispatch()
	x.poll("running")
	_, err := x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	x.poll("stopping")
	x.balance(1000, 1, 0)
	r.Event = "retired"
	x.report(r)
	x.balance(0, 0, 1)

	x.submit()
	_, err = x.st.CancelTraining(x.ctx, x.owner, x.id, x.now)
	x.check(err)
	x.poll("")
	x.balance(0, 0, 1)
}
