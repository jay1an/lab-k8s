package httpapi

import (
	"context"
	"sort"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
)

type workspaceImagesFile struct {
	Version     int                       `json:"version"`
	GeneratedAt string                    `json:"generated_at,omitempty"`
	ExpiresAt   string                    `json:"expires_at,omitempty"`
	Templates   []workspaceImagesTemplate `json:"templates,omitempty"`
	Items       []workspaceImageOption    `json:"items,omitempty"`
}
type workspaceImagesTemplate struct {
	TemplateSlug      string                       `json:"template_slug"`
	TemplateID        string                       `json:"template_id,omitempty"`
	TemplateVersionID string                       `json:"template_version_id"`
	Environments      []workspaceImagesEnvironment `json:"environments"`
}
type workspaceImagesEnvironment struct {
	Environment          string   `json:"environment"`
	Label                string   `json:"label"`
	Default              *bool    `json:"default,omitempty"`
	Jupyter              bool     `json:"jupyter"`
	ImageDigest          string   `json:"image_digest,omitempty"`
	ImageRef             string   `json:"image_ref,omitempty"`
	EnvironmentVersionID string   `json:"environment_version_id,omitempty"`
	VersionID            string   `json:"version_id,omitempty"`
	Pool                 string   `json:"pool,omitempty"`
	GPUTypeIDs           []string `json:"gpu_type_ids,omitempty"`
	MaxGPUCards          *int     `json:"max_gpu_cards,omitempty"`
}

type workspaceImageSource struct {
	Environment model.Environment
	Version     model.EnvironmentVersion
}

func templatesFromItems(items []workspaceImageOption) []workspaceImagesTemplate {
	by := map[string]*workspaceImagesTemplate{}
	for _, it := range items {
		key := it.TemplateSlug + "\x00" + it.TemplateVersionID
		t := by[key]
		if t == nil {
			t = &workspaceImagesTemplate{TemplateSlug: it.TemplateSlug, TemplateVersionID: it.TemplateVersionID}
			by[key] = t
		}
		var max *int
		if it.MaxGPUCards != 0 || it.Pool != "cpu" {
			v := it.MaxGPUCards
			max = &v
		}
		d := it.Default
		t.Environments = append(t.Environments, workspaceImagesEnvironment{Environment: it.Environment, Label: it.Label, Default: &d, Jupyter: it.Jupyter, Pool: it.Pool, GPUTypeIDs: it.GPUTypeIDs, MaxGPUCards: max})
	}
	out := make([]workspaceImagesTemplate, 0, len(by))
	for _, t := range by {
		out = append(out, *t)
	}
	sort.Slice(out, func(i, j int) bool {
		return out[i].TemplateSlug+out[i].TemplateVersionID < out[j].TemplateSlug+out[j].TemplateVersionID
	})
	return out
}

func (c *workspaceCatalog) resolveFileCandidates(ctx context.Context, file workspaceImagesFile, envs []model.Environment) []workspaceImageCandidate {
	var out []workspaceImageCandidate
	for _, t := range file.Templates {
		for _, e := range t.Environments {
			if item, ok := c.resolveFileEntry(ctx, t, e, envs); ok {
				out = append(out, item)
			}
		}
	}
	return out
}

func (c *workspaceCatalog) resolveFileEntry(ctx context.Context, t workspaceImagesTemplate, e workspaceImagesEnvironment, envs []model.Environment) (workspaceImageCandidate, bool) {
	envValue := strings.TrimSpace(e.Environment)
	if envValue == "" {
		return workspaceImageCandidate{}, false
	}
	tv, err := uuid.Parse(strings.TrimSpace(t.TemplateVersionID))
	if err != nil {
		return workspaceImageCandidate{}, false
	}
	digest := ""
	if strings.TrimSpace(e.ImageDigest) != "" {
		var err error
		digest, err = digestOf(e.ImageDigest)
		if err != nil {
			return workspaceImageCandidate{}, false
		}
	}
	if strings.TrimSpace(e.ImageRef) != "" {
		d, err := digestOf(e.ImageRef)
		if err != nil {
			return workspaceImageCandidate{}, false
		}
		if digest != "" && digest != d {
			return workspaceImageCandidate{}, false
		}
		digest = d
	}
	source, ok := findWorkspaceImageSource(envs, t, e, digest)
	if !ok {
		return workspaceImageCandidate{}, false
	}
	if source.Version.CoderTemplateID == nil || source.Version.CoderTemplateVersionID == nil || *source.Version.CoderTemplateVersionID != tv {
		return workspaceImageCandidate{}, false
	}
	if digest == "" {
		digest, _ = digestOf(source.Version.ImageRef)
	}
	if digest == "" {
		return workspaceImageCandidate{}, false
	}
	if srcDigest, _ := digestOf(source.Version.ImageRef); srcDigest != digest {
		return workspaceImageCandidate{}, false
	}
	if e.EnvironmentVersionID != "" && e.EnvironmentVersionID != source.Version.VersionID.String() {
		return workspaceImageCandidate{}, false
	}
	if e.VersionID != "" && e.VersionID != source.Version.VersionID.String() {
		return workspaceImageCandidate{}, false
	}
	templateID := *source.Version.CoderTemplateID
	if t.TemplateID != "" {
		id, err := uuid.Parse(t.TemplateID)
		if err != nil || id != templateID {
			return workspaceImageCandidate{}, false
		}
	}
	cacheEntry := c.lookup(ctx, templateID)
	if cacheEntry.err != nil {
		return workspaceImageCandidate{}, false
	}
	if cacheEntry.template.ActiveVersionID == uuid.Nil || cacheEntry.template.ActiveVersionID != tv {
		return workspaceImageCandidate{}, false
	}
	slug := cacheEntry.template.Name
	if t.TemplateSlug != "" && t.TemplateSlug != slug {
		return workspaceImageCandidate{}, false
	}
	envParam := cacheEntry.params["environment"]
	if !cacheEntry.params.Has("environment", envValue) {
		return workspaceImageCandidate{}, false
	}
	opt, ok := findCreationOption(source, slug, envValue)
	if !ok {
		if source.Environment.Series == "cpu-dev" && (e.Pool == "" || e.Pool == string(model.PoolCPU)) {
			opt = model.CreationOption{Pool: model.PoolCPU, TemplateSlug: slug, GPUTypeIDs: []string{}, CoderEnvironmentValue: envValue}
		} else {
			return workspaceImageCandidate{}, false
		}
	}
	if opt.Pool != model.PoolCPU && opt.Pool != model.PoolGPUStandard && opt.Pool != model.PoolGPUPremium {
		return workspaceImageCandidate{}, false
	}
	if e.Pool != "" && model.PoolID(e.Pool) != opt.Pool {
		return workspaceImageCandidate{}, false
	}
	if len(e.GPUTypeIDs) > 0 && !sameStringSet(e.GPUTypeIDs, opt.GPUTypeIDs) {
		return workspaceImageCandidate{}, false
	}
	max := opt.CardLimit()
	if e.MaxGPUCards != nil && *e.MaxGPUCards != max {
		return workspaceImageCandidate{}, false
	}
	if !c.allows(cacheEntry, opt) {
		return workspaceImageCandidate{}, false
	}
	label := strings.TrimSpace(e.Label)
	if label == "" {
		label = strings.TrimSpace(source.Environment.Name)
	}
	if label == "" || len([]rune(label)) > 80 {
		return workspaceImageCandidate{}, false
	}
	def := envDefaultIs(envParam, envValue)
	if e.Default != nil && (envParam.DefaultValue != "" || envParam.Default != "") && *e.Default != def {
		return workspaceImageCandidate{}, false
	}
	if e.Default != nil && envParam.DefaultValue == "" && envParam.Default == "" {
		def = *e.Default
	}
	option := imageOption(opt, tv, label, def, e.Jupyter)
	return workspaceImageCandidate{option: option, imageDigest: digest}, true
}

func findCreationOption(src workspaceImageSource, slug, envValue string) (model.CreationOption, bool) {
	var found *model.CreationOption
	for i := range src.Version.CreationOptions {
		o := src.Version.CreationOptions[i]
		if o.TemplateSlug == slug && o.CoderEnvironmentValue == envValue {
			if found != nil {
				return model.CreationOption{}, false
			}
			v := o
			found = &v
		}
	}
	if found == nil {
		return model.CreationOption{}, false
	}
	return *found, true
}

func findWorkspaceImageSource(envs []model.Environment, t workspaceImagesTemplate, e workspaceImagesEnvironment, digest string) (workspaceImageSource, bool) {
	var out []workspaceImageSource
	for _, env := range envs {
		for _, v := range env.Versions {
			if v.Status != "published" || v.CoderTemplateVersionID == nil {
				continue
			}
			tv, _ := uuid.Parse(t.TemplateVersionID)
			if tv == uuid.Nil || *v.CoderTemplateVersionID != tv {
				continue
			}
			if e.EnvironmentVersionID != "" && v.VersionID.String() != e.EnvironmentVersionID {
				continue
			}
			if e.VersionID != "" && v.VersionID.String() != e.VersionID {
				continue
			}
			if digest != "" {
				d, err := digestOf(v.ImageRef)
				if err != nil || d != digest {
					continue
				}
			}
			match := false
			for _, o := range v.CreationOptions {
				if o.TemplateSlug == t.TemplateSlug && o.CoderEnvironmentValue == e.Environment {
					match = true
				}
			}
			if !match && env.Series == "cpu-dev" && len(v.CreationOptions) == 0 && env.EnvironmentID == e.Environment {
				match = true
			}
			if !match {
				continue
			}
			out = append(out, workspaceImageSource{Environment: env, Version: v})
		}
	}
	if len(out) != 1 {
		return workspaceImageSource{}, false
	}
	return out[0], true
}
