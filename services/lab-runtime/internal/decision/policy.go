package decision

import (
	"context"
	"errors"
	"fmt"
	"time"

	"lab.example.org/lab-runtime/internal/policy"
)

// PolicyReader is the read-only subset of the W2 client that admission needs.
type PolicyReader interface {
	Snapshot(ctx context.Context, userID string) (policy.PolicySnapshot, error)
	Binding(ctx context.Context, workspaceID string) (policy.WorkspaceBinding, error)
}

// PolicyDecider answers admission from W2's trusted binding and snapshot.
//
// It has no side effects: W2's build-time admission endpoint reserves capacity,
// so calling it from a webhook would double count retries and dry runs. The
// binding already proves that a build with this spec was admitted for this
// user; the snapshot proves the account is still allowed to hold it now.
type PolicyDecider struct {
	Reader   PolicyReader
	Now      func() time.Time
	HomeNote func(userID string) string
}

func (d PolicyDecider) Name() string { return "policy-snapshot-v1" }

// Decide implements Provider.
func (d PolicyDecider) Decide(ctx context.Context, subject Subject, request Request) (Decision, error) {
	if d.Reader == nil {
		return Decision{}, errors.New("no policy reader configured")
	}
	now := time.Now().UTC()
	if d.Now != nil {
		now = d.Now().UTC()
	}

	binding, err := d.Reader.Binding(ctx, subject.WorkspaceID)
	if err != nil {
		var pErr *policy.Error
		if errors.As(err, &pErr) && pErr != nil && pErr.NotFound() {
			return deny(CodeAccessDenied, "workspace %s has no trusted binding", subject.WorkspaceID), nil
		}
		return Decision{}, err
	}
	if binding.CoderUserID != subject.UserID {
		return deny(CodeAccessDenied, "workspace is bound to a different account"), nil
	}
	if binding.Namespace != subject.Namespace {
		return deny(CodeAccessDenied, "workspace is bound to namespace %s, not %s", binding.Namespace, subject.Namespace), nil
	}

	pool := binding.Pool
	if pool == "" {
		pool = request.Pool
	}
	if request.Pool != "" && pool != "" && request.Pool != pool {
		return deny(CodeAccessDenied, "requested pool %q does not match the admitted pool %q", request.Pool, pool), nil
	}

	requested := policy.Spec{
		CPUMillicores: request.CPU,
		MemoryBytes:   request.Memory,
		GPUStandard:   request.GPU,
		ScratchBytes:  request.EphemeralStorage,
	}
	// The running object may never exceed the spec that was admitted for it.
	if !requested.Fits(binding.Spec) {
		return deny(CodeQuotaExceeded,
			"pod asks for %d mCPU/%d B/%d GPU but the admitted spec is %d mCPU/%d B/%d GPU",
			requested.CPUMillicores, requested.MemoryBytes, requested.GPUStandard,
			binding.Spec.CPUMillicores, binding.Spec.MemoryBytes, binding.Spec.GPUStandard), nil
	}

	snapshot, err := d.Reader.Snapshot(ctx, subject.UserID)
	if err != nil {
		return Decision{}, err
	}
	if !snapshot.HomeReady {
		return deny(CodeHomeNotReady, "the persistent home for this account is not ready"), nil
	}
	if len(snapshot.PoolsAllowed) > 0 && pool != "" && !contains(snapshot.PoolsAllowed, pool) {
		return deny(CodeAccessDenied, "pool %q is not allowed for this account", pool), nil
	}
	allowance := snapshot.Allowance(pool, now)
	if !requested.Fits(allowance) {
		return deny(CodeQuotaExceeded,
			"requested %d mCPU/%d B/%d GPU exceeds the allowance %d mCPU/%d B/%d GPU",
			requested.CPUMillicores, requested.MemoryBytes, requested.GPUStandard,
			allowance.CPUMillicores, allowance.MemoryBytes, allowance.GPUStandard), nil
	}

	return Decision{
		Allow:  true,
		Reason: "within the trusted binding and current allowance",
		Constraints: Constraints{
			// The claim allowlist is derived from the frozen naming rule, not
			// from a label the workspace can set.
			VolumeClaims: []string{homeClaim(subject.UserID), "datasets", "models"},
			Pools:        nonEmpty([]string{pool}),
			MaxCPU:       binding.Spec.CPUMillicores,
			MaxMemory:    binding.Spec.MemoryBytes,
			MaxGPU:       binding.Spec.TotalGPUs(),
			GPUModels:    nil,
		},
	}, nil
}

func deny(code, format string, args ...any) Decision {
	return Decision{Allow: false, Code: code, Reason: fmt.Sprintf(format, args...)}
}

func contains(list []string, want string) bool {
	for _, item := range list {
		if item == want {
			return true
		}
	}
	return false
}

func nonEmpty(list []string) []string {
	for _, item := range list {
		if item != "" {
			return list
		}
	}
	return nil
}

// homeClaim mirrors the frozen PVC rule home-<uuid32>.
func homeClaim(userID string) string {
	digits := make([]byte, 0, 32)
	for i := 0; i < len(userID); i++ {
		if userID[i] != '-' {
			digits = append(digits, userID[i])
		}
	}
	return "home-" + string(digits)
}
