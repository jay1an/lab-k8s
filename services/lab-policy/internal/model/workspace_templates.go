package model

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"regexp"
)

// InteractiveTemplate describes a reviewed Coder parameter contract. It
// does not grant cards. Each creation option may publish a smaller limit.
type InteractiveTemplate struct {
	Slug        string `json:"slug"`
	Pool        PoolID `json:"pool"`
	GPUTypeID   string `json:"gpu_type_id"`
	Model       string `json:"model"`
	ShortModel  string `json:"short_model"`
	MaxCards    int    `json:"max_cards"`
	LegacyCards int    `json:"legacy_cards"`
}

//go:embed workspace_templates.json
var workspaceTemplatesSource []byte

var workspaceTemplates = func() map[string]InteractiveTemplate {
	result, err := parseWorkspaceTemplates(workspaceTemplatesSource)
	if err != nil {
		panic(err)
	}
	return result
}()

// The workspace wire format permits up to 16 cards. The independent
// training API has its own contract and verified training environments.
const WorkspaceCardLimit = 16

func parseWorkspaceTemplates(raw []byte) (map[string]InteractiveTemplate, error) {
	var profiles []InteractiveTemplate
	if err := json.Unmarshal(raw, &profiles); err != nil {
		return nil, err
	}
	valid := regexp.MustCompile(`^[a-z][a-z0-9-]{2,63}$`)
	bySlug := make(map[string]InteractiveTemplate, len(profiles))
	if len(profiles) == 0 {
		return nil, fmt.Errorf("missing interactive templates")
	}
	for _, p := range profiles {
		if _, seen := bySlug[p.Slug]; seen || !valid.MatchString(p.Slug) {
			return nil, fmt.Errorf("invalid or duplicate interactive template %q", p.Slug)
		}
		cpu := p.Pool == PoolCPU && p.MaxCards == 0 && p.LegacyCards == 0 && p.GPUTypeID == "" && p.Model == "" && p.ShortModel == ""
		gpu := p.Pool == PoolGPUStandard && valid.MatchString(p.GPUTypeID) && p.Model != "" && p.ShortModel != "" &&
			p.MaxCards >= 1 && p.MaxCards <= WorkspaceCardLimit && p.LegacyCards >= 0 && p.LegacyCards <= p.MaxCards
		if !cpu && !gpu {
			return nil, fmt.Errorf("invalid interactive hardware for %s", p.Slug)
		}
		bySlug[p.Slug] = p
	}
	return bySlug, nil
}

func InteractiveProfile(slug string) (InteractiveTemplate, bool) {
	p, ok := workspaceTemplates[slug]
	return p, ok
}

// CardLimit preserves explicitly published zeroes. Only templates with
// a known historical contract may infer a limit for old records.
func (o CreationOption) CardLimit() int {
	if o.MaxGPUCards != nil {
		return *o.MaxGPUCards
	}
	if p, ok := InteractiveProfile(o.TemplateSlug); ok && p.Pool == o.Pool {
		return p.LegacyCards
	}
	return 0
}

func (p InteractiveTemplate) Accepts(o CreationOption) bool {
	if o.TemplateSlug != p.Slug || o.Pool != p.Pool {
		return false
	}
	count := o.CardLimit()
	if p.Pool == PoolCPU {
		return len(o.GPUTypeIDs) == 0 && count == 0
	}
	return count > 0 && count <= p.MaxCards && len(o.GPUTypeIDs) == 1 && o.GPUTypeIDs[0] == p.GPUTypeID
}
