package httpapi

import (
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/engine"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestGPUAuthorizationPoolBoundaries(t *testing.T) {
	now := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	grant := func(scope string, count int) model.Grant {
		return model.Grant{
			ID: uuid.New(), Pool: model.PoolGPUPremium, GPUScope: scope,
			MaxSpec: model.Spec{GPUPremium: count},
			MaxUses: 5, ValidFrom: now, ValidUntil: now.Add(time.Hour),
		}
	}
	std, premium := 4, 2
	temporary, totalCap, job := grant("tier_extra", 2), grant("tier", 3), grant(model.TrainingGrant, 2)
	view := store.GPUAuthorization{
		Account: engine.Account{
			Limits:   model.Budget{GPUStandard: &std, GPUPremium: &premium},
			Usage:    model.Counters{GPUStandard: 1, GPUPremium: 1},
			Reserved: model.Counters{GPUPremium: 1},
		},
		Grants:       []model.Grant{temporary, totalCap, job},
		ChargedCards: map[uuid.UUID]int{temporary.ID: 1},
	}
	got := gpuAuthorizations(view, now)
	if got.Limit != 6 || got.Used != 3 || got.Remaining != 3 || len(got.Items) != 2 {
		t.Fatalf("incorrect base totals or training grant exposed: %+v", got)
	}
	standard := got.Pools[model.PoolGPUStandard]
	if !standard.DirectEligible || standard.Remaining != 3 || standard.Extra != 0 || standard.Until != nil {
		t.Errorf("standard pool: %+v", standard)
	}
	pool := got.Pools[model.PoolGPUPremium]
	if !pool.DirectEligible || pool.Remaining != 1 || pool.RequestMax != 1 || pool.Extra != 2 ||
		pool.Effective != 4 || pool.Used != 1 || pool.Reserved != 1 {
		t.Errorf("premium pool: %+v", pool)
	}
	// The base two cards are held. Only the extra grant can raise that
	// ceiling, even though the older tier cap still permits a third card.
	extra, total := got.Items[0], got.Items[1]
	if extra.UsedCards != 1 || extra.RemainingCards != 1 || total.UsedCards != 2 || total.RemainingCards != 0 {
		t.Errorf("unexpected attribution: %+v", got.Items)
	}
	premium = 4
	got = gpuAuthorizations(view, now)
	if got.Items[1].RemainingCards != 1 || got.Pools[model.PoolGPUPremium].Remaining != 1 {
		t.Errorf("tier cap after increasing base: %+v", got)
	}
	// After an administrative budget reduction the effective ceiling may
	// sit below existing holds. Both grants must stop offering new cards.
	premium = 0
	got = gpuAuthorizations(view, now)
	if got.Pools[model.PoolGPUPremium].DirectEligible || got.Pools[model.PoolGPUPremium].Remaining != 0 || got.Items[0].RemainingCards != 0 || got.Items[1].RemainingCards != 0 {
		t.Errorf("lowered limit: %+v", got)
	}
}

func TestGPUAuthorizationModelGrantAndExhaustion(t *testing.T) {
	now := time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC)
	grant := model.Grant{
		ID: uuid.New(), Pool: model.PoolGPUStandard, GPUScope: "type",
		MaxSpec: model.Spec{GPUStandard: 2, GPUTypeID: "tesla-t4-16gb"},
		MaxUses: 1, ValidFrom: now, ValidUntil: now.Add(time.Hour),
	}
	view := store.GPUAuthorization{Grants: []model.Grant{grant}}
	got := gpuAuthorizations(view, now)
	if len(got.Items) != 1 || got.Items[0].RemainingCards != 2 || got.Pools[model.PoolGPUStandard].Remaining != 0 {
		t.Fatalf("model grant must stay model specific: %+v", got)
	}
	view.Grants[0].UsesConsumed = 1
	view.ChargedCards = map[uuid.UUID]int{grant.ID: 1}
	view.Account.Reserved.GPUStandard = 1
	item := gpuAuthorizations(view, now).Items[0]
	if item.UsedCards != 1 || item.RemainingCards != 0 || item.State != "EXHAUSTED" {
		t.Fatalf("exhausted: %+v", item)
	}
}
