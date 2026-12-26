package model

import (
	"encoding/json"
	"testing"
)

func TestInteractiveHardwareProfiles(t *testing.T) {
	eight := InteractiveTemplate{"lab-gpu-example", PoolGPUStandard, "example-80gb", "Example 80 GB", "Example", 8, 0}
	raw, err := json.Marshal([]InteractiveTemplate{eight})
	if err != nil {
		t.Fatal(err)
	}
	future, err := parseWorkspaceTemplates(raw)
	if err != nil {
		t.Fatal(err)
	}
	offered := CreationOption{TemplateSlug: eight.Slug, Pool: eight.Pool, GPUTypeIDs: []string{eight.GPUTypeID}}
	for n := 0; n <= 9; n++ {
		offered.MaxGPUCards = &n
		if future[eight.Slug].Accepts(offered) != (n >= 1 && n <= 8) {
			t.Errorf("unexpected limit for %d", n)
		}
	}
	offered.MaxGPUCards = &eight.MaxCards
	offered.GPUTypeIDs = []string{"tesla-t4-16gb"}
	if eight.Accepts(offered) {
		t.Fatal("different type accepted")
	}
	for _, bad := range []InteractiveTemplate{
		{Slug: eight.Slug, Pool: PoolCPU},
		{Slug: "lab-gpu-other", Pool: PoolGPUStandard, MaxCards: 1},
		{Slug: "lab-gpu-too-many", Pool: PoolGPUStandard, GPUTypeID: "future", Model: "GPU", ShortModel: "GPU", MaxCards: WorkspaceCardLimit + 1},
	} {
		raw, _ := json.Marshal([]InteractiveTemplate{eight, bad})
		if _, err := parseWorkspaceTemplates(raw); err == nil {
			t.Errorf("accepted %+v", bad)
		}
	}
}

func TestInteractiveLegacyLimitHasNarrowScope(t *testing.T) {
	option := CreationOption{Pool: PoolGPUStandard, TemplateSlug: "lab-gpu-t4", GPUTypeIDs: []string{"tesla-t4-16gb"}}
	p, ok := InteractiveProfile(option.TemplateSlug)
	if !ok || !p.Accepts(option) || option.CardLimit() != 1 {
		t.Fatal("legacy T4 single card is required")
	}
	zero := 0
	option.MaxGPUCards = &zero
	if option.CardLimit() != 0 || p.Accepts(option) {
		t.Fatal("explicit zero must not grant a card")
	}
	option.MaxGPUCards = nil
	option.TemplateSlug = "unknown"
	if option.CardLimit() != 0 || p.Accepts(option) {
		t.Fatal("implicit card for unrelated template")
	}
}
