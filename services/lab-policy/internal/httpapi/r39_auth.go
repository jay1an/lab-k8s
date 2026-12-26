package httpapi

import (
	"net/http"
	"time"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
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

func maxInt(a, b int) int {
	if a > b {
		return a
	}
	return b
}

func (s *Server) handleMyGPUAuthorizations(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	noStore(w)
	grants, err := s.Store.GrantsForSubject(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	live, err := s.Store.GrantLiveCards(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	acct, err := s.Store.GetAccount(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	sub, err := s.Store.GetSubject(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	limitCards, usedCards := 0, 0
	if acct.Limits.GPUStandard != nil {
		limitCards += *acct.Limits.GPUStandard
	}
	if acct.Limits.GPUPremium != nil {
		limitCards += *acct.Limits.GPUPremium
	}
	usedCards = int(acct.Usage.GPUStandard + acct.Usage.GPUPremium + acct.Reserved.GPUStandard + acct.Reserved.GPUPremium)
	items := []gpuAuthorization{}
	now := s.now()
	for _, g := range grants {
		allowed := g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium
		if allowed == 0 || g.GPUScope == model.TrainingGrant {
			continue
		}
		used := live[g.ID]
		remaining := allowed - used
		if remaining < 0 {
			remaining = 0
		}
		poolLimit, poolUsed, poolReserved := 0, 0, 0
		switch g.Pool {
		case model.PoolGPUStandard:
			if acct.Limits.GPUStandard != nil {
				poolLimit = *acct.Limits.GPUStandard
			}
			poolUsed = int(acct.Usage.GPUStandard)
			poolReserved = int(acct.Reserved.GPUStandard)
		case model.PoolGPUPremium:
			if acct.Limits.GPUPremium != nil {
				poolLimit = *acct.Limits.GPUPremium
			}
			poolUsed = int(acct.Usage.GPUPremium)
			poolReserved = int(acct.Reserved.GPUPremium)
		}
		if g.GPUScope == "tier" {
			used = poolUsed + poolReserved
		}
		remaining = allowed - used
		if hard := poolLimit - used; hard < remaining {
			remaining = hard
		}
		if remaining < 0 {
			remaining = 0
		}
		items = append(items, gpuAuthorization{GrantID: g.ID.String(), Pool: string(g.Pool),
			GPUTier: g.GPUTier, AllowedCards: allowed, UsedCards: used, RemainingCards: remaining,
			PoolLimitCards: poolLimit, PoolUsedCards: poolUsed, PoolReservedCards: poolReserved,
			State: string(g.StateAt(now)), ValidFrom: g.ValidFrom.UTC().Format(time.RFC3339),
			ValidUntil: g.ValidUntil.UTC().Format(time.RFC3339)})
	}
	pools := map[string]any{}
	for _, p := range []model.PoolID{model.PoolGPUStandard, model.PoolGPUPremium} {
		limit, used, reserved := 0, 0, 0
		if p == model.PoolGPUStandard {
			if acct.Limits.GPUStandard != nil {
				limit = *acct.Limits.GPUStandard
			}
			used, reserved = int(acct.Usage.GPUStandard), int(acct.Reserved.GPUStandard)
		} else {
			if acct.Limits.GPUPremium != nil {
				limit = *acct.Limits.GPUPremium
			}
			used, reserved = int(acct.Usage.GPUPremium), int(acct.Reserved.GPUPremium)
		}
		extraCards := 0
		var extraUntil *time.Time
		for _, g := range grants {
			if g.Pool != p || g.GPUScope != "tier_extra" || g.StateAt(now) != model.GrantActive {
				continue
			}
			extraCards += g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium
			if extraUntil == nil || g.ValidUntil.Before(*extraUntil) {
				t := g.ValidUntil
				extraUntil = &t
			}
		}
		effective := limit + extraCards
		remaining := effective - used - reserved
		if remaining < 0 {
			remaining = 0
		}
		// R40 total grants remain a cap when explicitly present; extra grants
		// are additional headroom and must not be double-counted.
		for _, g := range grants {
			if g.Pool != p || g.GPUScope != "tier" || g.StateAt(now) != model.GrantActive {
				continue
			}
			allowed := g.MaxSpec.GPUStandard + g.MaxSpec.GPUPremium
			r := allowed - used - reserved
			if r < 0 {
				r = 0
			}
			if r < remaining {
				remaining = r
			}
		}
		item := map[string]any{"pool": p, "direct_eligible": engine.TierAllows(sub.Tier, p),
			"base_cards": limit, "extra_cards": extraCards, "effective_limit_cards": effective,
			"account_limit_cards": limit, "account_used_cards": used, "account_reserved_cards": reserved,
			"remaining_cards": remaining, "request_max_cards": remaining}
		if extraUntil != nil {
			item["extra_valid_until"] = extraUntil.UTC().Format(time.RFC3339)
		} else {
			item["extra_valid_until"] = nil
		}
		pools[string(p)] = item
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items,
		"account_limit_cards": limitCards, "account_used_cards": usedCards,
		"account_remaining_cards": maxInt(0, limitCards-usedCards), "pools": pools})
}
