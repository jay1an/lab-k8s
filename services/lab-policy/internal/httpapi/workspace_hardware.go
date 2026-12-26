package httpapi

import (
	"context"
	"errors"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/workspacecatalog"
)

// One resolution per request. Published environment records can refer to
// the same template many times. Never reuse evidence across requests.
type workspaceCatalog struct {
	reader     coder.CatalogReader
	templates  map[uuid.UUID]*workspaceTemplate
	pools      map[model.PoolID]bool
	types      map[string]model.GPUType
	incomplete bool
}

type workspaceTemplate struct {
	template coder.Template
	params   workspacecatalog.Parameters
	err      error
}

func (c *workspaceCatalog) lookup(ctx context.Context, id uuid.UUID) *workspaceTemplate {
	if previous := c.templates[id]; previous != nil {
		return previous
	}
	t, err := c.reader.Template(ctx, id)
	entry := &workspaceTemplate{template: t, err: err}
	if entry.err == nil && (id == uuid.Nil || t.ID != id || t.Name == "" || t.ActiveVersionID == uuid.Nil) {
		entry.err = errors.New("unverified workspace template")
	}
	if entry.err == nil {
		params, err := c.reader.TemplateVersionRichParameters(ctx, t.ActiveVersionID)
		entry.params, entry.err = workspacecatalog.Inspect(params), err
	}
	if entry.err != nil {
		c.incomplete = true
	}
	c.templates[id] = entry
	return entry
}

func (c *workspaceCatalog) allows(t *workspaceTemplate, option model.CreationOption) bool {
	if !c.pools[option.Pool] || !t.params.Allows(t.template.Name, option) {
		return false
	}
	if option.Pool == model.PoolCPU {
		return len(option.GPUTypeIDs) == 0 && option.CardLimit() == 0
	}
	var tier string
	switch option.Pool {
	case model.PoolGPUStandard:
		tier = "standard"
	case model.PoolGPUPremium:
		tier = "premium"
	default:
		return false
	}
	seen := map[string]bool{}
	for _, id := range option.GPUTypeIDs {
		gt, ok := c.types[id]
		if !ok || seen[id] || gt.Tier != tier || !gt.WholeCard || !gt.Schedulable || gt.MixedCardNode {
			return false
		}
		seen[id] = true
	}
	return len(seen) > 0 && option.CardLimit() >= 0 && option.CardLimit() <= model.WorkspaceCardLimit
}
