package store

import (
	"context"
	"errors"
	"time"

	"github.com/google/uuid"
	"github.com/jackc/pgx/v5"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
)

// DecisionResult is the read-only answer for W3 admission.
type DecisionResult struct {
	Allow       bool
	Code        model.Code
	Reason      string
	DecisionID  uuid.UUID
	Constraints Constraints
}

// Constraints is what W3 must project for this object.
type Constraints struct {
	VolumeClaims          []string            `json:"volume_claims"`
	PublicVolumeClaims    []string            `json:"public_volume_claims"`
	HomeClaim             string              `json:"home_claim"`
	HomeVolume            string              `json:"home_volume"`
	HomeUID               int                 `json:"home_uid"`
	HomeGID               int                 `json:"home_gid"`
	HomeClass             string              `json:"home_class"`
	StorageClasses        []string            `json:"storage_classes"`
	GPUModels             []string            `json:"gpu_models"`
	GPUTypeID             string              `json:"gpu_type_id,omitempty"`
	GPUCount              int                 `json:"gpu_count,omitempty"`
	GPUNodeSelector       map[string]string   `json:"gpu_node_selector,omitempty"`
	GPUVisibleMemoryBytes int64               `json:"gpu_visible_memory_bytes,omitempty"`
	GPUWholeCard          bool                `json:"gpu_whole_card,omitempty"`
	SSD                   map[string]any      `json:"ssd,omitempty"`
	Pools                 []model.PoolID      `json:"pools"`
	MaxCPUMillicores      int64               `json:"max_cpu_millicores"`
	MaxMemoryBytes        int64               `json:"max_memory_bytes"`
	MaxGPU                int                 `json:"max_gpu"`
	ScratchMaxBytes       int64               `json:"scratch_max_bytes"`
	Exchange              *ExchangeProjection `json:"exchange,omitempty"`
}

// DecideInput is one webhook question. It must never write.
type DecideInput struct {
	SubjectID     uuid.UUID
	WorkspaceID   uuid.UUID
	BuildID       uuid.UUID
	ReservationID uuid.UUID
	SpecRevision  int64
	Namespace     string
	Pool          model.PoolID
	CPUMillicores int64
	MemoryBytes   int64
	GPUs          int
	Now           time.Time
}

// Decide answers an admission question without side effects: it does not
// reserve, commit or touch a grant. Repeated Deployment/ReplicaSet/Pod checks
// therefore cost nothing.
func (s *PG) Decide(ctx context.Context, in DecideInput) (*DecisionResult, error) {
	dec := &DecisionResult{DecisionID: uuid.New()}
	deny := func(code model.Code, reason string) (*DecisionResult, error) {
		dec.Allow, dec.Code, dec.Reason = false, code, reason
		return dec, nil
	}
	sub, err := s.GetSubject(ctx, in.SubjectID)
	if errors.Is(err, ErrNotFound) {
		return deny(model.CodeAccessDenied, "subject is not managed by the lab platform")
	}
	if err != nil {
		return nil, err
	}
	if sub.Status != model.AccountActive {
		return deny(model.CodeAccessDenied, "the account is suspended")
	}
	if in.Namespace != "" && in.Namespace != model.NamespaceFor(in.SubjectID) {
		return deny(model.CodeAccessDenied, "the namespace does not belong to this user")
	}
	ready, err := s.NamespaceReady(ctx, in.SubjectID)
	if err != nil {
		return nil, err
	}
	if !ready {
		return deny(model.CodeAccessDenied, "the user namespace is not projected yet")
	}

	// A trusted binding is mandatory. Without it we cannot prove which
	// workspace, owner or spec this object belongs to, so quota alone must not
	// make the object admissible.
	if in.WorkspaceID == uuid.Nil {
		return deny(model.CodeAccessDenied, "the request does not identify a workspace")
	}
	binding, err := s.LatestBinding(ctx, in.WorkspaceID)
	if err != nil {
		return nil, err
	}
	if binding == nil {
		return deny(model.CodeAccessDenied, "this workspace has no trusted binding")
	}
	if binding.CoderUserID != in.SubjectID {
		return deny(model.CodeAccessDenied, "the binding belongs to another user")
	}
	if in.Namespace != "" && binding.Namespace != in.Namespace {
		return deny(model.CodeAccessDenied, "the binding namespace does not match")
	}
	if in.BuildID == uuid.Nil || in.ReservationID == uuid.Nil || in.SpecRevision < 1 ||
		binding.BuildID == nil || *binding.BuildID != in.BuildID ||
		binding.ReservationID != in.ReservationID || binding.SpecRevision != in.SpecRevision {
		return deny(model.CodeAccessDenied, "the object does not match the trusted build and reservation")
	}
	if in.Pool != binding.Pool {
		return deny(model.CodeAccessDenied, "the requested pool does not match the trusted binding")
	}
	live, err := s.GetReservation(ctx, in.ReservationID)
	if errors.Is(err, ErrNotFound) {
		return deny(model.CodeAccessDenied, "this workspace has no live reservation")
	}
	if err != nil {
		return nil, err
	}
	if live == nil || live.WorkspaceID != in.WorkspaceID || live.SubjectID != in.SubjectID ||
		(live.State != model.ReservationReserved && live.State != model.ReservationCommitted) {
		return deny(model.CodeAccessDenied, "this workspace has no live reservation")
	}
	if in.CPUMillicores > binding.Spec.CPUMillicores ||
		in.MemoryBytes > binding.Spec.MemoryBytes ||
		int64(in.GPUs) > int64(binding.Spec.GPUStandard+binding.Spec.GPUPremium) {
		return deny(model.CodeAccessDenied, "the object exceeds the bound workspace spec")
	}

	home, err := s.GetHome(ctx, in.SubjectID)
	if err != nil {
		return nil, err
	}
	if home.Status != model.HomeReady || !home.Configured() {
		return deny(model.CodeHomeNotReady, "the personal home is not ready")
	}
	if home.VolumeName == "" || home.UID == nil || home.GID == nil {
		return deny(model.CodeHomeNotReady, "the personal home registration is incomplete")
	}
	// The immutable POSIX registration is authoritative when present. A Home row
	// must never silently override it; legacy NFS without a separate identity row
	// remains compatible, while a Longhorn Home requires the registration.
	var identityUID, identityGID int
	identityErr := s.pool.QueryRow(ctx, `SELECT uid,gid FROM home_identities WHERE owner_id=$1`, in.SubjectID).
		Scan(&identityUID, &identityGID)
	if identityErr == nil {
		if *home.UID != identityUID || *home.GID != identityGID {
			return deny(model.CodeHomeNotReady, "the personal home identity conflicts with the registered POSIX identity")
		}
	} else if !errors.Is(identityErr, pgx.ErrNoRows) {
		return nil, identityErr
	} else if home.BackendKind == "longhorn" {
		return deny(model.CodeHomeNotReady, "the Longhorn home has no registered POSIX identity")
	}
	homeClaim := home.Claim
	if homeClaim == "" {
		homeClaim = model.HomeClaim(in.SubjectID)
	}
	if home.BackendKind == "longhorn" && (home.StorageClass == "" || home.CSIDriver == "") {
		return deny(model.CodeHomeNotReady, "the Longhorn home registration is incomplete")
	}

	acct, err := s.GetAccount(ctx, in.SubjectID)
	if err != nil {
		return nil, err
	}
	grants, err := s.GrantsForSubject(ctx, in.SubjectID)
	if err != nil {
		return nil, err
	}
	effective := *acct
	for _, g := range grants {
		if g.GPUScope == "tier" || g.GPUScope == model.TrainingGrant {
			// R40 total tier authorization does not raise the Runtime quota.
			continue
		}
		if g.GPUScope == "tier_extra" {
			if g.StateAt(in.Now) == model.GrantActive {
				effective = *effective.WithGPUHeadroom(g.MaxSpec)
			}
			continue
		}
		current := live.GrantID != nil && g.ID == *live.GrantID
		if g.StateAt(in.Now) == model.GrantActive || (current && grantTimeValid(g, in.Now)) {
			effective = *effective.WithHeadroom(g.MaxSpec)
		}
	}

	req := model.Spec{CPUMillicores: in.CPUMillicores, MemoryBytes: in.MemoryBytes}
	if in.Pool == model.PoolGPUPremium {
		req.GPUPremium = in.GPUs
	} else {
		req.GPUStandard = in.GPUs
	}
	// Qualification before quota. Re-checking an already-admitted instance must
	// not consume or re-test the grant use count; a new instance still needs an
	// active grant with remaining uses.
	qualified := engine.TierAllows(sub.Tier, in.Pool)
	if !qualified && live.GrantID != nil {
		for _, g := range grants {
			if g.ID == *live.GrantID && grantTimeValid(g, in.Now) {
				qualified = true
			}
		}
	}
	if !qualified {
		qualified = grantCovers(grants, in.SubjectID, in.Pool, in.WorkspaceID, req, in.Now)
	}
	if !qualified && in.GPUs > 0 {
		// The daily base allowance is usable without a temporary grant even
		// when an old grant is expired or absent.
		limit, used := 0, 0
		if in.Pool == model.PoolGPUPremium {
			if acct.Limits.GPUPremium != nil {
				limit = *acct.Limits.GPUPremium
			}
			used = int(acct.Usage.GPUPremium + acct.Reserved.GPUPremium)
		} else {
			if acct.Limits.GPUStandard != nil {
				limit = *acct.Limits.GPUStandard
			}
			used = int(acct.Usage.GPUStandard + acct.Reserved.GPUStandard)
		}
		if live != nil {
			if in.Pool == model.PoolGPUPremium {
				used -= live.Spec.GPUPremium
			} else {
				used -= live.Spec.GPUStandard
			}
		}
		if used < 0 {
			used = 0
		}
		if limit > 0 && used+in.GPUs <= limit {
			qualified = true
		}
	}
	if !qualified {
		return deny(model.CodeApprovalRequired, "this pool requires an approved grant for the current tier")
	}

	// Do not count the current workspace twice: its own live reservation is
	// already inside reserved/used, so subtract it before adding this request.
	need := acct.Usage.AddSpec(req).AddSpec(acct.Reserved.Spec())
	need.CPUMillicores -= live.Spec.CPUMillicores
	need.MemoryBytes -= live.Spec.MemoryBytes
	need.GPUStandard -= int64(live.Spec.GPUStandard)
	need.GPUPremium -= int64(live.Spec.GPUPremium)
	if need.CPUMillicores < 0 {
		need.CPUMillicores = 0
	}
	if need.MemoryBytes < 0 {
		need.MemoryBytes = 0
	}
	if dim, over := need.Exceeds(effective.LimitsFor(req)); over {
		return deny(model.CodeQuotaExceeded, "the request would exceed the "+dim+" quota")
	}

	gpuCount := binding.Spec.GPUStandard + binding.Spec.GPUPremium
	var gpuModels []string
	var gpuType *model.GPUType
	if gpuCount > 0 {
		if binding.Spec.GPUTypeID == "" || live.Spec.GPUTypeID != binding.Spec.GPUTypeID {
			return deny(model.CodeAccessDenied, "the GPU type is missing or does not match the reserved type")
		}
		if !binding.GPUWholeCard || binding.GPUMixedCardNode || len(binding.GPUNodeSelector) == 0 ||
			binding.GPUVisibleMemoryBytes <= 0 {
			return deny(model.CodeAccessDenied, "the binding has no immutable trusted GPU constraints")
		}
		gpuType = &model.GPUType{TypeID: binding.Spec.GPUTypeID, WholeCard: binding.GPUWholeCard,
			MixedCardNode: binding.GPUMixedCardNode, NodeSelector: binding.GPUNodeSelector,
			VisibleMemoryBytes: binding.GPUVisibleMemoryBytes, NominalMemoryBytes: binding.GPUNominalMemoryBytes}
		gpuModels = []string{binding.Spec.GPUTypeID}
	}
	var ssdConstraint map[string]any
	claims := []string{model.HomeClaim(in.SubjectID)}
	if space, serr := s.GetSSDSpace(ctx, in.SubjectID); serr == nil && space.Status == "READY" {
		claims = append(claims, space.Claim)
		ssdConstraint = map[string]any{"space_id": space.SpaceID, "owner_id": space.OwnerID, "status": space.Status, "backend_ready": space.BackendReady, "binding_ready": space.BindingReady, "claim": space.Claim,
			"pv": space.PVName, "namespace": space.Namespace, "uid": space.UID, "gid": space.GID,
			"project_id": space.ProjectID, "effective_bytes": space.EffectiveBytes,
			"revision": space.Revision}
	}
	var exchange *ExchangeProjection
	if ex, exErr := s.exchangeByCoder(ctx, nil, in.SubjectID); exErr == nil && ex != nil {
		exchange = &ExchangeProjection{StorageID: ex.StorageID, Claim: ex.Claim, PosixUID: ex.PosixUID, CapacityBytes: ExchangeCapacityBytes, Generation: ex.Generation, Phase: ex.Phase, PVCUID: ex.PVCUID, VolumeHandle: ex.VolumeHandle, FullAccountDisabled: !ex.IdentityActive}
	} else if exErr != nil {
		return nil, exErr
	}
	dec.Allow = true
	dec.Constraints = Constraints{
		VolumeClaims: claims,
		HomeClaim:    homeClaim,
		HomeVolume:   home.VolumeName,
		HomeUID:      *home.UID,
		HomeGID:      *home.GID,
		HomeClass:    home.StorageClass,
		GPUModels:    gpuModels,
		SSD:          ssdConstraint,
		GPUTypeID: func() string {
			if gpuType != nil {
				return gpuType.TypeID
			}
			return ""
		}(),
		GPUCount: gpuCount,
		GPUNodeSelector: func() map[string]string {
			if gpuType != nil {
				return gpuType.NodeSelector
			}
			return nil
		}(),
		GPUVisibleMemoryBytes: func() int64 {
			if gpuType != nil {
				return gpuType.VisibleMemoryBytes
			}
			return 0
		}(),
		GPUWholeCard:     gpuType != nil && gpuType.WholeCard,
		Pools:            []model.PoolID{in.Pool},
		MaxCPUMillicores: effective.Limits.CPUMillicoresValue(),
		MaxMemoryBytes:   effective.Limits.MemoryBytesValue(),
		MaxGPU:           int(effective.Limits.GPUValue()),
		ScratchMaxBytes:  binding.Spec.ScratchBytes,
		Exchange:         exchange,
	}
	return dec, nil
}

// LiveReservationFor returns a RESERVED or COMMITTED reservation for a
// workspace, or nil.
func (s *PG) LiveReservationFor(ctx context.Context, ws uuid.UUID) (*model.Reservation, error) {
	var id uuid.UUID
	err := s.pool.QueryRow(ctx, `SELECT id FROM reservations WHERE workspace_id=$1
		AND state IN ('RESERVED','COMMITTED') ORDER BY created_at DESC LIMIT 1`, ws).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	return s.GetReservation(ctx, id)
}

// NamespaceReady reports whether W3 projected this user namespace.
func (s *PG) NamespaceReady(ctx context.Context, id uuid.UUID) (bool, error) {
	var ready bool
	err := s.pool.QueryRow(ctx, `SELECT ready FROM namespace_status WHERE coder_user_id=$1`, id).Scan(&ready)
	if errors.Is(err, pgx.ErrNoRows) {
		return false, nil
	}
	return ready, err
}

// UpsertNamespaceStatus records the W3 projection result.
func (s *PG) UpsertNamespaceStatus(ctx context.Context, st model.NamespaceStatusRow, now time.Time) error {
	_, err := s.pool.Exec(ctx, `INSERT INTO namespace_status
		(coder_user_id, namespace, ready, suspended, applied, revision, message, reported_at)
		VALUES ($1,$2,$3,$4,$5,$6,$7,$8)
		ON CONFLICT (coder_user_id) DO UPDATE SET namespace=$2, ready=$3, suspended=$4,
			applied=$5, revision=GREATEST(namespace_status.revision, $6), message=$7, reported_at=$8`,
		st.CoderUserID, st.Namespace, st.Ready, st.Suspended, st.Applied, st.Revision, st.Message, now)
	return err
}

// LatestBinding returns the newest spec revision for a workspace.
func (s *PG) LatestBinding(ctx context.Context, ws uuid.UUID) (*model.WorkspaceBinding, error) {
	var b model.WorkspaceBinding
	err := s.pool.QueryRow(ctx, `SELECT workspace_id, workspace_name, coder_user_id, template_id,
		template_version_id, namespace, pool_id, cpu_millicores, memory_bytes, gpu_standard, gpu_premium, gpu_type_id,
		scratch_bytes, reservation_id, build_id, registered_at, spec_revision, COALESCE(gpu_node_selector,'{}'::jsonb), COALESCE(gpu_visible_memory_bytes,0), COALESCE(gpu_nominal_memory_bytes,0), gpu_whole_card, gpu_mixed_card_node
		FROM workspace_bindings WHERE workspace_id=$1 ORDER BY spec_revision DESC LIMIT 1`, ws).
		Scan(&b.WorkspaceID, &b.WorkspaceName, &b.CoderUserID, &b.TemplateID, &b.TemplateVersionID,
			&b.Namespace, &b.Pool, &b.Spec.CPUMillicores, &b.Spec.MemoryBytes, &b.Spec.GPUStandard,
			&b.Spec.GPUPremium, &b.Spec.GPUTypeID, &b.Spec.ScratchBytes, &b.ReservationID, &b.BuildID, &b.RegisteredAt,
			&b.SpecRevision, &b.GPUNodeSelector, &b.GPUVisibleMemoryBytes, &b.GPUNominalMemoryBytes, &b.GPUWholeCard, &b.GPUMixedCardNode)
	if errors.Is(err, pgx.ErrNoRows) {
		return nil, nil
	}
	return &b, err
}

// grantCovers reports whether any grant authorises this request for the
// subject, pool and workspace. Uses are checked by the caller's state.
func grantCovers(grants []model.Grant, subject uuid.UUID, pool model.PoolID, ws uuid.UUID, req model.Spec, now time.Time) bool {
	for _, g := range grants {
		if ok, _ := g.Covers(subject, pool, req, &ws, now); ok {
			return true
		}
	}
	return false
}

// grantTimeValid ignores the use counter: it only answers whether the grant is
// inside its window and not revoked.
func grantTimeValid(g model.Grant, now time.Time) bool {
	if g.RevokedAt != nil {
		return false
	}
	return !now.Before(g.ValidFrom) && now.Before(g.ValidUntil)
}
