package offboard

import (
	"context"
	"fmt"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

// Suspension is a separate action. Losing access to the exchange claim
// alone never authorizes suspending an account.
func (e *Executor) ensureAccountSuspended(ctx context.Context, state *State, user policy.User, now time.Time) {
	ex := user.Exchange
	if !ex.FullAccountDisabled {
		kind := "not-disabled"
		if user.Status == "suspended" {
			kind = "global-suspended"
		}
		state.Account = AccountState{State: kind, UpdatedAt: now}
		return
	}
	if state.Account.State == "suspended" || state.Account.NextAttempt.After(now) {
		return
	}
	if err := e.suspend(ctx, state, ex); err != nil {
		attempt := state.Account.Attempt + 1
		state.Account = AccountState{State: StateFailed, Attempt: attempt, LastError: err.Error(), NextAttempt: e.backoff(attempt, now), UpdatedAt: now}
		return
	}
	state.Account = AccountState{State: "suspended", UpdatedAt: now}
}

func (e *Executor) suspend(ctx context.Context, state *State, ex *policy.ExchangeProjection) error {
	if err := e.confirmWrite(ctx, state, ex, true); err != nil {
		return err
	}
	writeCtx, cancel := e.writeContext(ctx, state)
	status, err := e.Coder.SuspendUser(writeCtx, e.OwnerID)
	cancel()
	if err != nil {
		return err
	}
	if status != "suspended" {
		return fmt.Errorf("coder suspend returned status %q", status)
	}
	readback, err := e.Coder.UserStatus(ctx, e.OwnerID)
	if err != nil {
		return fmt.Errorf("read back Coder user status: %w", err)
	}
	if readback != "suspended" {
		return fmt.Errorf("Coder user status readback is %q", readback)
	}
	return nil
}
