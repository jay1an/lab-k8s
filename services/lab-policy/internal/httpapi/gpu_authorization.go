package httpapi

import (
	"net/http"
	"time"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type gpuAuthorization struct {
	GrantID           string `json:"grant_id"`
	Pool              string `json:"pool"`
	GPUTier           string `json:"gpu_tier,omitempty"`
	AllowedCards      int    `json:"allowed_cards"`
	UsedCards         int    `json:"used_cards"`
	RemainingCards    int    `json:"remaining_cards"`
	PoolLimitCards    int    `json:"pool_limit_cards"`
	PoolUsedCards     int    `json:"pool_used_cards"`
	PoolReservedCards int    `json:"pool_reserved_cards"`
	State             string `json:"state"`
	ValidFrom         string `json:"valid_from"`
	ValidUntil        string `json:"valid_until"`
}

type gpuPoolAuthorization struct {
	Pool           model.PoolID `json:"pool"`
	DirectEligible bool         `json:"direct_eligible"`
	Base           int          `json:"base_cards"`
	Extra          int          `json:"extra_cards"`
	Effective      int          `json:"effective_limit_cards"`
	Limit          int          `json:"account_limit_cards"`
	Used           int          `json:"account_used_cards"`
	Reserved       int          `json:"account_reserved_cards"`
	Remaining      int          `json:"remaining_cards"`
	RequestMax     int          `json:"request_max_cards"`
	Until          *string      `json:"extra_valid_until"`
}

type gpuAuthorizationView struct {
	Items     []gpuAuthorization                    `json:"items"`
	Pools     map[model.PoolID]gpuPoolAuthorization `json:"pools"`
	Limit     int                                   `json:"account_limit_cards"`
	Used      int                                   `json:"account_used_cards"`
	Remaining int                                   `json:"account_remaining_cards"`
}

func (s *Server) handleMyGPUAuthorizations(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	view, err := s.Store.GPUAuthorization(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	writeJSON(w, http.StatusOK, gpuAuthorizations(view, s.now()))
}

func gpuAuthorizations(view store.GPUAuthorization, now time.Time) gpuAuthorizationView {
	result := gpuAuthorizationView{
		Items: []gpuAuthorization{},
		Pools: make(map[model.PoolID]gpuPoolAuthorization, 2),
	}
	for _, id := range []model.PoolID{model.PoolGPUStandard, model.PoolGPUPremium} {
		cards := view.Account.GPUCards(id)
		result.Pools[id] = poolAuthorization(id, view.Tier, cards, view.Grants, now)
		// The top-level fields describe the permanent budget across both pools.
		result.Limit += cards.Base
		result.Used += cards.Held()
	}
	result.Remaining = max(0, result.Limit-result.Used)
	for _, grant := range view.Grants {
		if grant.GPUScope == model.TrainingGrant || grant.MaxSpec.GPUStandard+grant.MaxSpec.GPUPremium == 0 {
			continue
		}
		pool, ok := result.Pools[grant.Pool]
		if !ok {
			continue
		}
		result.Items = append(result.Items, pool.authorization(grant, view.ChargedCards[grant.ID], now))
	}
	return result
}

func poolAuthorization(
	id model.PoolID, tier model.Tier, cards engine.GPUCards,
	grants []model.Grant, now time.Time,
) gpuPoolAuthorization {
	pool := gpuPoolAuthorization{
		Pool:           id,
		DirectEligible: engine.TierAllows(tier, id),
		Base:           cards.Base,
		Limit:          cards.Base,
		Used:           cards.Used,
		Reserved:       cards.Reserved,
	}
	var earliest time.Time
	var ceiling *int
	for _, g := range grants {
		if g.Pool != id || g.StateAt(now) != model.GrantActive {
			continue
		}
		allowed := g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium
		switch g.GPUScope {
		case "tier_extra":
			pool.Extra += allowed
			if earliest.IsZero() || g.ValidUntil.Before(earliest) {
				earliest = g.ValidUntil
			}
		case "tier":
			// Older approvals are absolute caps. They never increase the base.
			if ceiling == nil || allowed < *ceiling {
				ceiling = &allowed
			}
		}
	}
	if !earliest.IsZero() {
		until := earliest.UTC().Format(time.RFC3339)
		pool.Until = &until
	}
	pool.Effective = cards.Base + pool.Extra
	available := pool.Effective
	if ceiling != nil {
		available = min(available, *ceiling)
	}
	pool.Remaining = max(0, available-cards.Held())
	pool.RequestMax = pool.Remaining
	return pool
}

func (p gpuPoolAuthorization) authorization(g model.Grant, charged int, now time.Time) gpuAuthorization {
	allowed := g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium
	held := p.Used + p.Reserved
	// A legacy model-specific approval raises the ceiling only for its
	// own model. A tier cap includes all holds, an extra grant only its share.
	free := p.Base + allowed - held
	switch g.GPUScope {
	case "tier":
		charged = held
		free = p.Base - held
	case "tier_extra":
		free = p.Remaining
	}
	state := g.StateAt(now)
	remaining := 0
	if state == model.GrantActive {
		remaining = max(0, min(allowed-charged, free))
	}
	return gpuAuthorization{
		GrantID:           g.ID.String(),
		Pool:              string(g.Pool),
		GPUTier:           g.GPUTier,
		AllowedCards:      allowed,
		UsedCards:         charged,
		RemainingCards:    remaining,
		PoolLimitCards:    p.Base,
		PoolUsedCards:     p.Used,
		PoolReservedCards: p.Reserved,
		State:             string(state),
		ValidFrom:         g.ValidFrom.UTC().Format(time.RFC3339),
		ValidUntil:        g.ValidUntil.UTC().Format(time.RFC3339),
	}
}
