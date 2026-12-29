package homebackup

import (
	"context"
	"fmt"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

// StateSource reads the current desired state (owner/Home readiness/settings).
type StateSource interface {
	DesiredState(context.Context, int64) (policy.DesiredState, error)
}

// Scanner is Collector in production; tests may substitute a bounded fake.
type Scanner interface {
	Scan(context.Context, ScanTarget) (Observation, error)
}

// Loop is an opt-in periodic observer. It sends results only; it never creates
// tasks, changes a schedule or triggers a backup. Each scanner is serial.
// When both are enabled, the source, clock and error handler may be called
// concurrently by the backup and placement scanners.
type Loop struct {
	ObserveDaily    bool
	ManagedStudents bool
	Scanner         Scanner
	Locations       *LocationCollector
	Source          StateSource
	Owners          []string
	Interval        time.Duration
	Now             func() time.Time
	OnError         func(error)
}

// Run blocks until ctx is cancelled. A loop with no scope is not started by the
// production process; this guard prevents an accidental all-user observer.
func (l *Loop) Run(ctx context.Context) error {
	if l.Scanner == nil || l.Source == nil {
		return fmt.Errorf("observer scanner/source is not configured")
	}
	scope := map[string]bool{}
	for _, id := range l.Owners {
		if id != "" {
			scope[id] = true
		}
	}
	if len(scope) == 0 {
		return fmt.Errorf("observer owner scope is required")
	}
	interval := l.Interval
	if interval <= 0 {
		interval = 30 * time.Second
	}
	now := l.Now
	if now == nil {
		now = time.Now
	}
	// Placement and backup receipts have different freshness windows. Keep
	// them independent under this one lease, including shutdown and retries.
	if l.ObserveDaily && l.Locations != nil {
		locations, cancel := context.WithCancel(ctx)
		done := make(chan struct{})
		go func() {
			defer close(done)
			l.runLocations(locations, scope, now)
		}()
		defer func() {
			cancel()
			<-done
		}()
	}
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		l.scan(ctx, scope, now)
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
		}
	}
}

// forEachHome is the one membership boundary for both observations.
// Owners from the original installation are scoped explicitly. Only a
// validated managed enrollment can join automatically.
func (l *Loop) forEachHome(state policy.DesiredState, scope map[string]bool, visit func(policy.User)) {
	seen := map[string]bool{}
	for _, user := range state.Users {
		if seen[user.UserID] || !user.Home.Ready || user.Home.Claim == "" {
			continue
		}
		if !scope[user.UserID] {
			if !l.ObserveDaily || !l.ManagedStudents || !user.ManagedStudent {
				continue
			}
			if err := user.Validate(); err != nil {
				l.fail(fmt.Errorf("invalid enrollment binding: %w", err))
				continue
			}
		}
		seen[user.UserID] = true
		visit(user)
	}
}

func (l *Loop) scan(ctx context.Context, scope map[string]bool, now func() time.Time) {
	if err := ctx.Err(); err != nil {
		return
	}
	state, err := l.Source.DesiredState(ctx, 0)
	if err != nil {
		l.fail(err)
		return
	}
	// All students share one listing per pass. PVC, PV and volume ownership
	// checks still use the current binding for each student.
	scanner := l.Scanner
	if collector, ok := scanner.(*Collector); ok {
		scanner = collector.startRound(ctx)
	}
	l.forEachHome(state, scope, func(user policy.User) {
		if ctx.Err() != nil {
			return
		}
		// The lab schedule runs independently. Prefer a configured personal
		// schedule when present. Never start a second task for the observer.
		personal := user.Home.BackupEnabled && user.Home.BackupFrequency != "" && user.Home.BackupFrequency != "manual"
		if !personal && !l.ObserveDaily {
			return
		}
		_, err := scanner.Scan(ctx, ScanTarget{PlatformDaily: !personal, OwnerID: user.UserID, Namespace: user.Namespace, Claim: user.Home.Claim, ObservedAt: now()})
		if err != nil {
			l.fail(err)
		}
	})
}

func (l *Loop) fail(err error) {
	if l.OnError != nil {
		l.OnError(err)
	}
}

// A failed location refresh must not keep any other account or backup from
// progressing. Only a new inventory can refresh the observation time.
func (l *Loop) runLocations(ctx context.Context, scope map[string]bool, now func() time.Time) {
	ticker := time.NewTicker(time.Minute)
	defer ticker.Stop()
	for ctx.Err() == nil {
		bounded, cancel := context.WithTimeout(ctx, 25*time.Second)
		err := l.refreshLocations(bounded, scope, now)
		cancel()
		if err != nil && ctx.Err() == nil {
			l.fail(err)
		}
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

func (l *Loop) refreshLocations(ctx context.Context, scope map[string]bool, now func() time.Time) error {
	state, err := l.Source.DesiredState(ctx, 0)
	if err != nil {
		return fmt.Errorf("Home locations: cannot read current membership")
	}
	var homes []policy.User
	l.forEachHome(state, scope, func(user policy.User) {
		if user.Home.BackendKind == "longhorn" {
			homes = append(homes, user)
		}
	})
	return l.Locations.collect(ctx, homes, now().UTC())
}
