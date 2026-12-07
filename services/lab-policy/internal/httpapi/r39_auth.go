package httpapi

import (
	"net/http"
	"time"

	"lab.internal/lab-policy/internal/auth"
)

type gpuAuthorization struct {
	GrantID        string `json:"grant_id"`
	Pool           string `json:"pool"`
	GPUTier        string `json:"gpu_tier,omitempty"`
	AllowedCards   int    `json:"allowed_cards"`
	UsedCards      int    `json:"used_cards"`
	RemainingCards int    `json:"remaining_cards"`
	State          string `json:"state"`
	ValidFrom      string `json:"valid_from"`
	ValidUntil     string `json:"valid_until"`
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
		if allowed == 0 {
			continue
		}
		used := live[g.ID]
		remaining := allowed - used
		if remaining < 0 {
			remaining = 0
		}
		items = append(items, gpuAuthorization{GrantID: g.ID.String(), Pool: string(g.Pool),
			GPUTier: g.GPUTier, AllowedCards: allowed, UsedCards: used, RemainingCards: remaining,
			State: string(g.StateAt(now)), ValidFrom: g.ValidFrom.UTC().Format(time.RFC3339),
			ValidUntil: g.ValidUntil.UTC().Format(time.RFC3339)})
	}
	writeJSON(w, http.StatusOK, map[string]any{"items": items,
		"account_limit_cards": limitCards, "account_used_cards": usedCards,
		"account_remaining_cards": maxInt(0, limitCards-usedCards)})
}
