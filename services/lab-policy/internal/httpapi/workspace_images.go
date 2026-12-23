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

var imageDigestPattern = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)

type workspaceImageSource struct {
	Environment model.Environment
	Version     model.EnvironmentVersion
}

type workspaceImageCandidate struct {
	option      workspaceImageOption
	source      workspaceImageSource
	imageDigest string
	fileDefault *bool
	fileMax     *int
	filePool    string
	fileGPU     []string
	templateID  uuid.UUID
	templateVer uuid.UUID
	fromFile    bool
}

type workspaceImageTemplateCache struct {
	template coder.Template
	params   []coder.RichParameter
	err      error
	loaded   bool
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
	cache := map[uuid.UUID]*workspaceImageTemplateCache{}
	var candidates []workspaceImageCandidate
	var failedTemplates map[string]bool
	if file != nil {
		if len(file.Templates) == 0 && len(file.Items) > 0 {
			file.Templates = templatesFromItems(file.Items)
		}
		failedTemplates = map[string]bool{}
		candidates = s.resolveFileCandidates(ctx, *file, envs, reader, cache, poolOpen, failedTemplates)
	} else {
		failedTemplates = map[string]bool{}
		candidates = s.resolveFallbackCandidates(ctx, envs, reader, cache, poolOpen, failedTemplates)
	}
	items := dedupeWorkspaceImages(candidates)
	if len(items) == 0 && len(failedTemplates) > 0 {
		return nil, model.NewError(model.CodeUnavailable, "Coder template catalog is unavailable").WithRetryable()
	}
	items = s.appendPersonalWorkspaceImages(ctx, viewer, items)
	return items, nil
}

func (s *Server) appendPersonalWorkspaceImages(ctx context.Context, viewer uuid.UUID, official []workspaceImageOption) []workspaceImageOption {
	if !s.personalOwnerEnabled(viewer) {
		return official
	}
	all, err := s.Store.ListPersonalImages(ctx, nil, true)
	if err != nil {
		return official
	}
	var reader coder.CatalogReader
	if s.Coder != nil {
		reader, _ = s.Coder.(coder.CatalogReader)
	}
	if reader == nil {
		return official
	}
	support := map[string]bool{}
	pin := s.PersonalImagePilotVersion
	candidate := coder.TemplateVersion{}
	if pin != uuid.Nil {
		if viewer != s.PersonalImagePilotOwner {
			return official
		}
		candidate, err = s.Coder.TemplateVersion(ctx, pin)
		if err != nil || candidate.ID != pin || candidate.TemplateID == uuid.Nil {
			return official
		}
	}
	var out []workspaceImageOption
	for i := range all {
		p := all[i]
		if !s.personalInScope(&p) || p.Status != "ready" || (p.OwnerID != viewer && p.Visibility != "public") {
			continue
		}
		if !personalDigestRE.MatchString(p.Digest) || p.ImageRef != "lab.local/personal@"+p.Digest {
			continue
		}
		var template workspaceImageOption
		found := false
		for _, off := range official {
			if off.Pool == string(p.Pool) && off.Kind == "" {
				template = off
				found = true
				break
			}
		}
		if !found {
			continue
		}
		if pin != uuid.Nil {
			activeID, parseErr := uuid.Parse(template.TemplateVersionID)
			if parseErr != nil {
				continue
			}
			active, lookupErr := s.Coder.TemplateVersion(ctx, activeID)
			if lookupErr != nil || active.ID != activeID || active.TemplateID != candidate.TemplateID {
				continue
			}
			template.TemplateVersionID = pin.String()
		}
		key := template.TemplateSlug + "/" + template.TemplateVersionID
		ok, seen := support[key]
		if !seen {
			pp, err := reader.TemplateVersionRichParameters(ctx, uuid.MustParse(template.TemplateVersionID))
			if err == nil {
				for _, par := range pp {
					if par.Name == "personal_image_id" && par.Type == "string" {
						ok = true
					}
				}
			}
			support[key] = ok
		}
		if !ok {
			continue
		}
		label := strings.TrimSpace(p.Name)
		if label == "" || len([]rune(label)) > 80 {
			label = "个人镜像"
		}
		env := "pi-" + strings.ReplaceAll(p.ID.String(), "-", "")
		out = append(out, workspaceImageOption{TemplateSlug: template.TemplateSlug, TemplateVersionID: template.TemplateVersionID,
			Environment: env, Label: label, Pool: string(p.Pool), Default: false, Jupyter: p.Jupyter,
			GPUTypeIDs: append([]string{}, template.GPUTypeIDs...), MaxGPUCards: template.MaxGPUCards,
			Kind: "personal", PersonalImageID: p.ID.String(), Visibility: p.Visibility, PinVersion: pin != uuid.Nil})
	}
	if len(out) == 0 {
		return official
	}
	combined := append(append([]workspaceImageOption(nil), official...), out...)
	sort.SliceStable(combined, func(i, j int) bool {
		if combined[i].TemplateSlug != combined[j].TemplateSlug {
			return combined[i].TemplateSlug < combined[j].TemplateSlug
		}
		if combined[i].Default != combined[j].Default {
			return combined[i].Default
		}
		return combined[i].Environment < combined[j].Environment
	})
	return combined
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

func (s *Server) resolveFileCandidates(ctx context.Context, file workspaceImagesFile, envs []model.Environment, reader coder.CatalogReader, cache map[uuid.UUID]*workspaceImageTemplateCache, poolOpen map[model.PoolID]bool, failed map[string]bool) []workspaceImageCandidate {
	var out []workspaceImageCandidate
	for _, t := range file.Templates {
		tv, _ := uuid.Parse(strings.TrimSpace(t.TemplateVersionID))
		for _, e := range t.Environments {
			entry := e
			c, ok := s.resolveFileEntry(ctx, t, entry, envs, reader, cache, poolOpen)
			if !ok {
				if err := cacheErr(cache, t); err != nil {
					failed[t.TemplateSlug] = true
				}
				continue
			}
			_ = tv
			out = append(out, c)
		}
	}
	return out
}

func cacheErr(cache map[uuid.UUID]*workspaceImageTemplateCache, t workspaceImagesTemplate) error {
	id, err := uuid.Parse(t.TemplateID)
	if err != nil {
		return nil
	}
	if c := cache[id]; c != nil {
		return c.err
	}
	return nil
}

func (s *Server) resolveFileEntry(ctx context.Context, t workspaceImagesTemplate, e workspaceImagesEnvironment, envs []model.Environment, reader coder.CatalogReader, cache map[uuid.UUID]*workspaceImageTemplateCache, poolOpen map[model.PoolID]bool) (workspaceImageCandidate, bool) {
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
	cacheEntry := getTemplateCache(ctx, reader, cache, templateID)
	if cacheEntry.err != nil {
		return workspaceImageCandidate{}, false
	}
	if cacheEntry.template.ActiveVersionID == uuid.Nil || cacheEntry.template.ActiveVersionID != tv {
		return workspaceImageCandidate{}, false
	}
	slug := cacheEntry.template.Name
	if slug == "" {
		slug = t.TemplateSlug
	}
	if t.TemplateSlug != "" && t.TemplateSlug != slug {
		return workspaceImageCandidate{}, false
	}
	if slug == "" {
		return workspaceImageCandidate{}, false
	}
	envParam := findEnvironmentParameter(cacheEntry.params)
	if envParam == nil || !containsOption(envParam.Options, envValue) {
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
	max := normalizedMaxCards(opt)
	if e.MaxGPUCards != nil && *e.MaxGPUCards != max {
		return workspaceImageCandidate{}, false
	}
	if !poolOpen[opt.Pool] {
		return workspaceImageCandidate{}, false
	}
	if !s.validImagePool(ctx, opt) {
		return workspaceImageCandidate{}, false
	}
	label := strings.TrimSpace(e.Label)
	if label == "" {
		label = strings.TrimSpace(source.Environment.Name)
	}
	if label == "" || len([]rune(label)) > 80 {
		return workspaceImageCandidate{}, false
	}
	def := s.envDefaultIs(envParam, envValue)
	if e.Default != nil && (envParam.DefaultValue != "" || envParam.Default != "") && *e.Default != def {
		return workspaceImageCandidate{}, false
	}
	if e.Default != nil && envParam.DefaultValue == "" && envParam.Default == "" {
		def = *e.Default
	}
	option := workspaceImageOption{TemplateSlug: slug, TemplateVersionID: tv.String(), Environment: envValue, Label: label, Pool: string(opt.Pool), Default: def, Jupyter: e.Jupyter, GPUTypeIDs: append([]string(nil), opt.GPUTypeIDs...), MaxGPUCards: max}
	if option.GPUTypeIDs == nil {
		option.GPUTypeIDs = []string{}
	}
	return workspaceImageCandidate{option: option, source: source, imageDigest: digest, fileDefault: e.Default, fileMax: e.MaxGPUCards, filePool: e.Pool, fileGPU: e.GPUTypeIDs, templateID: templateID, templateVer: tv, fromFile: true}, true
}

func (s *Server) resolveFallbackCandidates(ctx context.Context, envs []model.Environment, reader coder.CatalogReader, cache map[uuid.UUID]*workspaceImageTemplateCache, poolOpen map[model.PoolID]bool, failed map[string]bool) []workspaceImageCandidate {
	var out []workspaceImageCandidate
	for _, env := range envs {
		for _, v := range env.Versions {
			if v.Status != "published" || v.CoderTemplateID == nil || v.CoderTemplateVersionID == nil {
				continue
			}
			if _, err := digestOf(v.ImageRef); err != nil {
				continue
			}
			ce := getTemplateCache(ctx, reader, cache, *v.CoderTemplateID)
			if ce.err != nil {
				failed[v.CoderTemplateID.String()] = true
				continue
			}
			if ce.template.ActiveVersionID == uuid.Nil || ce.template.ActiveVersionID != *v.CoderTemplateVersionID {
				continue
			}
			slug := ce.template.Name
			if slug == "" {
				for _, o := range v.CreationOptions {
					if o.TemplateSlug != "" {
						slug = o.TemplateSlug
						break
					}
				}
			}
			if slug == "" {
				continue
			}
			param := findEnvironmentParameter(ce.params)
			if param == nil || len(param.Options) == 0 {
				continue
			}
			options := v.CreationOptions
			if len(options) == 0 && env.Series == "cpu-dev" && containsOption(param.Options, env.EnvironmentID) {
				options = []model.CreationOption{{Pool: model.PoolCPU, TemplateSlug: slug, GPUTypeIDs: []string{}, CoderEnvironmentValue: env.EnvironmentID}}
			}
			for _, opt := range options {
				if !containsOption(param.Options, opt.CoderEnvironmentValue) || !poolOpen[opt.Pool] || !s.validImagePool(ctx, opt) {
					continue
				}
				label := strings.TrimSpace(env.Name)
				if label == "" || len([]rune(label)) > 80 {
					continue
				}
				digest, _ := digestOf(v.ImageRef)
				max := normalizedMaxCards(opt)
				option := workspaceImageOption{TemplateSlug: slug, TemplateVersionID: v.CoderTemplateVersionID.String(), Environment: opt.CoderEnvironmentValue, Label: label, Pool: string(opt.Pool), Default: s.envDefaultIs(param, opt.CoderEnvironmentValue), Jupyter: false, GPUTypeIDs: append([]string(nil), opt.GPUTypeIDs...), MaxGPUCards: max}
				if option.GPUTypeIDs == nil {
					option.GPUTypeIDs = []string{}
				}
				out = append(out, workspaceImageCandidate{option: option, source: workspaceImageSource{Environment: env, Version: v}, imageDigest: digest, templateID: *v.CoderTemplateID, templateVer: *v.CoderTemplateVersionID})
			}
		}
	}
	return out
}

func getTemplateCache(ctx context.Context, reader coder.CatalogReader, cache map[uuid.UUID]*workspaceImageTemplateCache, id uuid.UUID) *workspaceImageTemplateCache {
	if c := cache[id]; c != nil {
		return c
	}
	c := &workspaceImageTemplateCache{loaded: true}
	c.template, c.err = reader.Template(ctx, id)
	if c.err == nil {
		c.params, c.err = reader.TemplateVersionRichParameters(ctx, c.template.ActiveVersionID)
	}
	cache[id] = c
	return c
}

func findEnvironmentParameter(params []coder.RichParameter) *coder.RichParameter {
	for i := range params {
		if params[i].Name == "environment" {
			return &params[i]
		}
	}
	return nil
}
func containsOption(opts []string, v string) bool {
	for _, o := range opts {
		if o == v {
			return true
		}
	}
	return false
}

// envDefault is defined separately below to keep default selection explicit.
func (s *Server) envDefaultIs(p *coder.RichParameter, env string) bool {
	if p == nil {
		return false
	}
	d := p.DefaultValue
	if d == "" {
		d = p.Default
	}
	return d != "" && d == env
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

func normalizedMaxCards(o model.CreationOption) int {
	if o.Pool == model.PoolCPU {
		return 0
	}
	if o.MaxGPUCards != nil {
		return *o.MaxGPUCards
	}
	if o.Pool == model.PoolGPUStandard && o.TemplateSlug == "lab-gpu-t4" {
		return 1
	}
	return 0
}

func (s *Server) validImagePool(ctx context.Context, o model.CreationOption) bool {
	switch o.Pool {
	case model.PoolCPU:
		return len(o.GPUTypeIDs) == 0 && normalizedMaxCards(o) == 0
	case model.PoolGPUStandard, model.PoolGPUPremium:
		if len(o.GPUTypeIDs) == 0 {
			return false
		}
		wantTier := "standard"
		if o.Pool == model.PoolGPUPremium {
			wantTier = "premium"
		}
		seen := map[string]bool{}
		for _, id := range o.GPUTypeIDs {
			if seen[id] {
				return false
			}
			seen[id] = true
			gt, err := s.Store.GetGPUType(ctx, id)
			if err != nil || gt.Tier != wantTier || !gt.WholeCard || !gt.Schedulable {
				return false
			}
		}
		m := normalizedMaxCards(o)
		if m < 0 || m > 16 {
			return false
		}
		return true
	}
	return false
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
