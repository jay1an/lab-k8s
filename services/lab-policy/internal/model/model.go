// Package model holds the vocabulary of the lab platform policy contract:
// identifiers, compute specs in canonical units, budgets, and the lifecycle
// states shared by the HTTP API, the ledger and the storage layer.
package model

// Tier is a frozen compatibility label for old API readers and namespace
// metadata. It never determines compute access or an administrative role.
type Tier string

const (
	TierBasic    Tier = "basic"
	TierGPU      Tier = "gpu"
	TierAdvanced Tier = "advanced"
)

func (t Tier) Valid() bool {
	switch t {
	case TierBasic, TierGPU, TierAdvanced:
		return true
	}
	return false
}

// PoolID classifies hardware for scheduling and scarcity policy. It is not a
// ranking of GPU performance.
type PoolID string

const (
	PoolCPU         PoolID = "cpu"
	PoolGPUStandard PoolID = "gpu-standard"
	PoolGPUPremium  PoolID = "gpu-premium"
	PoolSystem      PoolID = "system"
)

// GPUTierForPool maps a policy pool to the user-facing GPU tier.
func GPUTierForPool(p PoolID) string {
	switch p {
	case PoolGPUStandard:
		return "standard"
	case PoolGPUPremium:
		return "premium"
	default:
		return ""
	}
}

func (p PoolID) Valid() bool {
	switch p {
	case PoolCPU, PoolGPUStandard, PoolGPUPremium:
		return true
	}
	return false
}

type AccountStatus string

const (
	AccountActive    AccountStatus = "active"
	AccountSuspended AccountStatus = "suspended"
)

type RequestStatus string

const (
	RequestPending   RequestStatus = "PENDING"
	RequestApproved  RequestStatus = "APPROVED"
	RequestRejected  RequestStatus = "REJECTED"
	RequestCancelled RequestStatus = "CANCELLED"
	RequestExpired   RequestStatus = "EXPIRED"
)

type GrantState string

const (
	GrantScheduled GrantState = "SCHEDULED"
	GrantActive    GrantState = "ACTIVE"
	GrantExpired   GrantState = "EXPIRED"
	GrantRevoked   GrantState = "REVOKED"
	GrantInUse     GrantState = "IN_USE"
	GrantExhausted GrantState = "EXHAUSTED"
)

type ReservationState string

const (
	ReservationReserved  ReservationState = "RESERVED"
	ReservationCommitted ReservationState = "COMMITTED"
	ReservationReleased  ReservationState = "RELEASED"
	ReservationExpired   ReservationState = "EXPIRED"
)

type HomeStatus string

const (
	HomeNotConfigured HomeStatus = "NOT_CONFIGURED"
	HomeProvisioning  HomeStatus = "PROVISIONING"
	HomeReady         HomeStatus = "READY"
	HomeFailed        HomeStatus = "FAILED"
	HomeSuspended     HomeStatus = "SUSPENDED"
)

type ReleaseReason string

const (
	ReleaseBuildFailed     ReleaseReason = "build_failed"
	ReleaseClientCancelled ReleaseReason = "client_cancelled"
	ReleaseTimedOut        ReleaseReason = "timed_out"
	ReleaseSpecChanged     ReleaseReason = "spec_changed"
	ReleaseReclaimed       ReleaseReason = "reclaimed"
	ReleaseNeverCreated    ReleaseReason = "never_created"
	ReleaseAdmin           ReleaseReason = "admin"
)

// Spec is a canonical compute request. CPU is integer millicores, memory and
// storage are integer bytes, GPUs are whole cards.
type Spec struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
	GPUStandard   int   `json:"gpu_standard"`
	GPUPremium    int   `json:"gpu_premium"`
	// GPUTypeID is the trusted catalog type for a typed GPU request. The
	// standard/premium counters remain the total-budget buckets; the type is
	// never inferred from a user label or image.
	GPUTypeID    string `json:"gpu_type_id,omitempty"`
	ScratchBytes int64  `json:"scratch_bytes,omitempty"`
}

// Add sums two specs dimension by dimension.
func (s Spec) Add(o Spec) Spec {
	return Spec{
		CPUMillicores: s.CPUMillicores + o.CPUMillicores,
		MemoryBytes:   s.MemoryBytes + o.MemoryBytes,
		GPUStandard:   s.GPUStandard + o.GPUStandard,
		GPUPremium:    s.GPUPremium + o.GPUPremium,
		GPUTypeID:     s.GPUTypeID,
		ScratchBytes:  s.ScratchBytes + o.ScratchBytes,
	}
}

// Fits reports whether s is no larger than limit in every dimension.
func (s Spec) Fits(limit Spec) bool {
	return s.CPUMillicores <= limit.CPUMillicores &&
		s.MemoryBytes <= limit.MemoryBytes &&
		s.GPUStandard <= limit.GPUStandard &&
		s.GPUPremium <= limit.GPUPremium &&
		s.ScratchBytes <= limit.ScratchBytes
}

func (s Spec) IsZero() bool { return s == Spec{} }

// Budget is a per-user ceiling. A nil field means "not configured", which the
// engine treats as zero rather than unlimited: a new account must never start
// with unbounded quota.
type Budget struct {
	CPUMillicores *int64 `json:"cpu_millicores"`
	MemoryBytes   *int64 `json:"memory_bytes"`
	GPUStandard   *int   `json:"gpu_standard"`
	GPUPremium    *int   `json:"gpu_premium"`
	MaxWorkspaces *int   `json:"max_workspaces"`
	ScratchBytes  *int64 `json:"scratch_bytes"`
	HomeBytes     *int64 `json:"home_bytes"`
}

// Counters is an accumulated quantity, used for both usage and reservations.
type Counters struct {
	CPUMillicores int64 `json:"cpu_millicores"`
	MemoryBytes   int64 `json:"memory_bytes"`
	GPUStandard   int64 `json:"gpu_standard"`
	GPUPremium    int64 `json:"gpu_premium"`
	Workspaces    int64 `json:"workspaces"`
	ScratchBytes  int64 `json:"scratch_bytes"`
	HomeBytes     int64 `json:"home_bytes"`
}

func (c Counters) Spec() Spec {
	return Spec{
		CPUMillicores: c.CPUMillicores,
		MemoryBytes:   c.MemoryBytes,
		GPUStandard:   int(c.GPUStandard),
		GPUPremium:    int(c.GPUPremium),
		ScratchBytes:  c.ScratchBytes,
	}
}

func (c Counters) AddSpec(s Spec) Counters {
	c.CPUMillicores += s.CPUMillicores
	c.MemoryBytes += s.MemoryBytes
	c.GPUStandard += int64(s.GPUStandard)
	c.GPUPremium += int64(s.GPUPremium)
	c.ScratchBytes += s.ScratchBytes
	return c
}

func (c Counters) SubSpec(s Spec) (Counters, bool) {
	c.CPUMillicores -= s.CPUMillicores
	c.MemoryBytes -= s.MemoryBytes
	c.GPUStandard -= int64(s.GPUStandard)
	c.GPUPremium -= int64(s.GPUPremium)
	c.ScratchBytes -= s.ScratchBytes
	ok := c.CPUMillicores >= 0 && c.MemoryBytes >= 0 && c.GPUStandard >= 0 &&
		c.GPUPremium >= 0 && c.ScratchBytes >= 0
	return c, ok
}

// Exceeds reports whether the counters break the budget in any dimension.
// Unconfigured (nil) limits are always exceeded by a positive demand.
func (c Counters) Exceeds(b Budget) (dim string, over bool) {
	check := func(name string, v int64, l *int64) (string, bool) {
		if l == nil {
			if v > 0 {
				return name, true
			}
			return "", false
		}
		if v > *l {
			return name, true
		}
		return "", false
	}
	if d, o := check("cpu_millicores", c.CPUMillicores, b.CPUMillicores); o {
		return d, true
	}
	if d, o := check("memory_bytes", c.MemoryBytes, b.MemoryBytes); o {
		return d, true
	}
	if d, o := check("gpu_standard", c.GPUStandard, intPtr(b.GPUStandard)); o {
		return d, true
	}
	if d, o := check("gpu_premium", c.GPUPremium, intPtr(b.GPUPremium)); o {
		return d, true
	}
	if d, o := check("workspaces", c.Workspaces, intPtr(b.MaxWorkspaces)); o {
		return d, true
	}
	if d, o := check("scratch_bytes", c.ScratchBytes, b.ScratchBytes); o {
		return d, true
	}
	return "", false
}

func intPtr(v *int) *int64 {
	if v == nil {
		return nil
	}
	x := int64(*v)
	return &x
}
