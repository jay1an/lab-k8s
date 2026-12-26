package httpapi

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"
	"os"
	"regexp"
	"sort"
	"strings"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

type workspaceImageOption struct {
	TemplateSlug      string   `json:"template_slug"`
	TemplateVersionID string   `json:"template_version_id"`
	Environment       string   `json:"environment"`
	Label             string   `json:"label"`
	Pool              string   `json:"pool"`
	Default           bool     `json:"default"`
	Jupyter           bool     `json:"jupyter"`
	GPUTypeIDs        []string `json:"gpu_type_ids"`
	MaxGPUCards       int      `json:"max_gpu_cards"`
	Kind              string   `json:"kind,omitempty"`
	PersonalImageID   string   `json:"personal_image_id,omitempty"`
	Visibility        string   `json:"visibility,omitempty"`
	PinVersion        bool     `json:"pin_version,omitempty"`
}

var imageDigestPattern = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)

type workspaceImageCandidate struct {
	option      workspaceImageOption
	imageDigest string
}

// handleListWorkspaceImages is the authenticated read-only creation catalog.
// It does not grant quota or reveal image addresses/credentials/template
// variables. Coder active versions and public rich parameters are verified
// independently for each template so CPU remains available when GPU fails.
func (s *Server) handleListWorkspaceImages(w http.ResponseWriter, r *http.Request, id *auth.Identity) {
	if id == nil {
		writeErr(w, r, model.NewError(model.CodeUnauthenticated, "a Coder session is required"))
		return
	}
	options, err := s.buildWorkspaceImages(r.Context(), id.SubjectID)
	if err != nil {
		writeErr(w, r, err)
		return
	}
	if options == nil {
		options = []workspaceImageOption{}
	}
	writeJSON(w, 200, map[string]any{"items": options})
}

func (s *Server) buildWorkspaceImages(ctx context.Context, viewer uuid.UUID) ([]workspaceImageOption, error) {
	envs, err := s.Store.ListEnvironments(ctx, false)
	if err != nil {
		return nil, err
	}
	pools, err := s.Store.ListPools(ctx)
	if err != nil {
		return nil, err
	}
	poolOpen := map[model.PoolID]bool{}
	for _, p := range pools {
		poolOpen[p.ID] = p.Open
	}
	var file *workspaceImagesFile
	catalogPath := s.WorkspaceImagesCatalog
	if catalogPath == "" {
		catalogPath = os.Getenv("LAB_POLICY_WORKSPACE_IMAGES_CATALOG")
	}
	if catalogPath != "" {
		raw, err := os.ReadFile(catalogPath)
		if err != nil {
			return nil, model.NewError(model.CodeUnavailable, "workspace image catalog is unavailable").WithRetryable()
		}
		var parsed workspaceImagesFile
		if err := json.Unmarshal(raw, &parsed); err != nil {
			return nil, model.NewError(model.CodeUnavailable, "workspace image catalog is invalid").WithRetryable()
		}
		if parsed.Version > 1 {
			return nil, model.NewError(model.CodeUnavailable, "workspace image catalog version is unsupported").WithRetryable()
		}
		if parsed.ExpiresAt != "" {
			expiry, err := time.Parse(time.RFC3339, parsed.ExpiresAt)
			if err != nil || s.now().UTC().After(expiry) {
				return nil, model.NewError(model.CodeUnavailable, "workspace image catalog is stale").WithRetryable()
			}
		}
		file = &parsed
	}
	reader, _ := s.Coder.(coder.CatalogReader)
	if reader == nil {
		// A readable Coder inventory is required to prove the active version and
		// public environment options. Without it nothing is trustworthy.
		if file != nil || len(envs) > 0 {
			return nil, model.NewError(model.CodeUnavailable, "Coder template catalog is unavailable").WithRetryable()
		}
		return []workspaceImageOption{}, nil
	}
	types, err := s.Store.ListGPUTypes(ctx)
	catalog := workspaceCatalog{reader: reader, templates: map[uuid.UUID]*workspaceTemplate{},
		pools: poolOpen, types: make(map[string]model.GPUType, len(types)), incomplete: err != nil}
	if err == nil {
		for _, gt := range types {
			catalog.types[gt.TypeID] = gt
		}
	}
	var candidates []workspaceImageCandidate
	if file != nil {
		if len(file.Templates) == 0 && len(file.Items) > 0 {
			file.Templates = templatesFromItems(file.Items)
		}
		candidates = catalog.resolveFileCandidates(ctx, *file, envs)
	} else {
		candidates = catalog.resolveFallbackCandidates(ctx, envs)
	}
	items := dedupeWorkspaceImages(candidates)
	if len(items) == 0 && catalog.incomplete {
		return nil, model.NewError(model.CodeUnavailable, "Coder template catalog is unavailable").WithRetryable()
	}
	items = s.appendPersonalWorkspaceImages(ctx, viewer, items)
	return items, nil
}

func imageOption(o model.CreationOption, version uuid.UUID, label string, defaultOption, jupyter bool) workspaceImageOption {
	return workspaceImageOption{
		TemplateSlug: o.TemplateSlug, TemplateVersionID: version.String(), Environment: o.CoderEnvironmentValue,
		Label: label, Pool: string(o.Pool), Default: defaultOption, Jupyter: jupyter,
		GPUTypeIDs: append([]string{}, o.GPUTypeIDs...), MaxGPUCards: o.CardLimit(),
	}
}

// Only used when there is no mounted release catalog. Require the same
// active template and hardware checks as the pinned-file path.
func (c *workspaceCatalog) resolveFallbackCandidates(ctx context.Context, envs []model.Environment) []workspaceImageCandidate {
	var out []workspaceImageCandidate
	for _, env := range envs {
		for _, v := range env.Versions {
			if v.Status != "published" || v.CoderTemplateID == nil || v.CoderTemplateVersionID == nil {
				continue
			}
			digest, err := digestOf(v.ImageRef)
			if err != nil {
				continue
			}
			ce := c.lookup(ctx, *v.CoderTemplateID)
			if ce.err != nil || ce.template.ActiveVersionID != *v.CoderTemplateVersionID {
				continue
			}
			slug := ce.template.Name
			param := ce.params["environment"]
			if len(param.Options) == 0 {
				continue
			}
			options := v.CreationOptions
			if len(options) == 0 && env.Series == "cpu-dev" && ce.params.Has("environment", env.EnvironmentID) {
				options = []model.CreationOption{{Pool: model.PoolCPU, TemplateSlug: slug, GPUTypeIDs: []string{}, CoderEnvironmentValue: env.EnvironmentID}}
			}
			for _, opt := range options {
				if !c.allows(ce, opt) {
					continue
				}
				label := strings.TrimSpace(env.Name)
				if label == "" || len([]rune(label)) > 80 {
					continue
				}
				option := imageOption(opt, *v.CoderTemplateVersionID, label, envDefaultIs(param, opt.CoderEnvironmentValue), false)
				out = append(out, workspaceImageCandidate{option: option, imageDigest: digest})
			}
		}
	}
	return out
}

func envDefaultIs(p coder.RichParameter, env string) bool {
	d := p.DefaultValue
	if d == "" {
		d = p.Default
	}
	return d != "" && d == env
}

func digestOf(ref string) (string, error) {
	ref = strings.TrimSpace(ref)
	if imageDigestPattern.MatchString(ref) {
		return ref, nil
	}
	i := strings.LastIndex(ref, "@")
	if i < 0 {
		return "", errors.New("no digest")
	}
	d := ref[i+1:]
	if !imageDigestPattern.MatchString(d) {
		return "", errors.New("not a digest")
	}
	return d, nil
}

func sameStringSet(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	set := map[string]int{}
	for _, x := range a {
		set[x]++
	}
	for _, x := range b {
		if set[x] == 0 {
			return false
		}
		set[x]--
	}
	return true
}

func dedupeWorkspaceImages(in []workspaceImageCandidate) []workspaceImageOption {
	by := map[string]workspaceImageCandidate{}
	bad := map[string]bool{}
	order := []string{}
	for _, c := range in {
		key := c.option.TemplateSlug + "\x00" + c.option.Environment
		if bad[key] {
			continue
		}
		old, ok := by[key]
		if !ok {
			by[key] = c
			order = append(order, key)
			continue
		}
		if old.option.TemplateVersionID != c.option.TemplateVersionID || old.option.Pool != c.option.Pool || old.option.Label != c.option.Label ||
			old.option.Jupyter != c.option.Jupyter || old.option.Default != c.option.Default || !sameStringSet(old.option.GPUTypeIDs, c.option.GPUTypeIDs) ||
			old.imageDigest != c.imageDigest {
			bad[key] = true
			delete(by, key)
			continue
		}
		if c.option.MaxGPUCards > old.option.MaxGPUCards {
			old.option.MaxGPUCards = c.option.MaxGPUCards
			by[key] = old
		}
	}
	out := []workspaceImageOption{}
	for _, key := range order {
		if c, ok := by[key]; ok {
			out = append(out, c.option)
		}
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].TemplateSlug != out[j].TemplateSlug {
			return out[i].TemplateSlug < out[j].TemplateSlug
		}
		if out[i].Default != out[j].Default {
			return out[i].Default
		}
		return out[i].Environment < out[j].Environment
	})
	return out
}
