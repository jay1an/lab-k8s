// Command lab-policy-workspace-catalog generates the non-sensitive
// workspace-images catalog input from the trusted Policy environment catalog
// and the read-only Coder template API. It writes only digests, labels and
// approved option metadata; it never writes template variable values.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/signal"
	"sort"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

type catalog struct {
	Version     int               `json:"version"`
	GeneratedAt string            `json:"generated_at"`
	ExpiresAt   string            `json:"expires_at"`
	Templates   []catalogTemplate `json:"templates"`
}
type catalogTemplate struct {
	TemplateSlug      string               `json:"template_slug"`
	TemplateID        string               `json:"template_id"`
	TemplateVersionID string               `json:"template_version_id"`
	Environments      []catalogEnvironment `json:"environments"`
}
type catalogEnvironment struct {
	Environment          string   `json:"environment"`
	Label                string   `json:"label"`
	Default              bool     `json:"default"`
	Jupyter              bool     `json:"jupyter"`
	ImageDigest          string   `json:"image_digest"`
	EnvironmentVersionID string   `json:"environment_version_id"`
	Pool                 string   `json:"pool,omitempty"`
	GPUTypeIDs           []string `json:"gpu_type_ids,omitempty"`
	MaxGPUCards          *int     `json:"max_gpu_cards,omitempty"`
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "lab-policy-workspace-catalog:", err)
		os.Exit(1)
	}
}

func run() error {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()
	out := strings.TrimSpace(os.Getenv("LAB_WORKSPACE_CATALOG_OUT"))
	if out == "" && len(os.Args) > 1 {
		out = os.Args[1]
	}
	if out == "" {
		return errors.New("LAB_WORKSPACE_CATALOG_OUT or output path is required")
	}
	dsn := strings.TrimSpace(os.Getenv("LAB_POLICY_DATABASE_URL"))
	if dsn == "" {
		return errors.New("LAB_POLICY_DATABASE_URL is required")
	}
	coderURL := strings.TrimSpace(os.Getenv("LAB_POLICY_CODER_URL"))
	coderToken := strings.TrimSpace(os.Getenv("LAB_POLICY_CODER_TOKEN"))
	if coderURL == "" || coderToken == "" {
		return errors.New("LAB_POLICY_CODER_URL and LAB_POLICY_CODER_TOKEN are required")
	}
	ttl := 24 * time.Hour
	if raw := strings.TrimSpace(os.Getenv("LAB_WORKSPACE_CATALOG_TTL_HOURS")); raw != "" {
		h, err := strconv.Atoi(raw)
		if err != nil || h < 1 || h > 720 {
			return errors.New("LAB_WORKSPACE_CATALOG_TTL_HOURS must be 1..720")
		}
		ttl = time.Duration(h) * time.Hour
	}
	pg, err := store.OpenReadOnly(ctx, dsn)
	if err != nil {
		return err
	}
	defer pg.Close()
	envs, err := pg.ListEnvironments(ctx, false)
	if err != nil {
		return err
	}
	cc := coder.New(coderURL, coderToken)
	now := time.Now().UTC()
	file := catalog{Version: 1, GeneratedAt: now.Format(time.RFC3339), ExpiresAt: now.Add(ttl).Format(time.RFC3339)}
	seen := map[string]bool{}
	for _, env := range envs {
		for _, v := range env.Versions {
			if v.Status != "published" || v.CoderTemplateID == nil || v.CoderTemplateVersionID == nil {
				continue
			}
			digest := digestOf(v.ImageRef)
			if digest == "" {
				continue
			}
			tpl, err := cc.Template(ctx, *v.CoderTemplateID)
			if err != nil {
				return fmt.Errorf("template %s: %w", *v.CoderTemplateID, err)
			}
			if tpl.ActiveVersionID == uuid.Nil || tpl.ActiveVersionID != *v.CoderTemplateVersionID || tpl.Name == "" {
				return fmt.Errorf("template version drift for environment %s", env.EnvironmentID)
			}
			params, err := cc.TemplateVersionRichParameters(ctx, tpl.ActiveVersionID)
			if err != nil {
				return err
			}
			param := findEnvironment(params)
			if param == nil || len(param.Options) == 0 {
				continue
			}
			vars, err := cc.TemplateVersionVariables(ctx, tpl.ActiveVersionID)
			if err != nil {
				return fmt.Errorf("read approved template variables: %w", err)
			}
			values := map[string]string{}
			for _, row := range vars {
				if row.Sensitive {
					return errors.New("sensitive template variable cannot be used for catalog generation")
				}
				values[row.Name] = row.Value
			}
			var imageCatalog map[string]string
			if err := json.Unmarshal([]byte(values["image_catalog"]), &imageCatalog); err != nil {
				return fmt.Errorf("invalid image_catalog for %s", tpl.Name)
			}
			envJupyter := map[string]bool{}
			if raw := values["environment_jupyterlab"]; raw != "" {
				if err := json.Unmarshal([]byte(raw), &envJupyter); err != nil {
					return fmt.Errorf("invalid environment_jupyterlab for %s", tpl.Name)
				}
			}
			defaultEnv := values["default_environment"]
			options := v.CreationOptions
			if len(options) == 0 && env.Series == "cpu-dev" {
				for _, opt := range param.Options {
					if imageCatalog[opt] != "" && digestOf(imageCatalog[opt]) == digest {
						options = append(options, model.CreationOption{Pool: model.PoolCPU, TemplateSlug: tpl.Name, GPUTypeIDs: []string{}, CoderEnvironmentValue: opt})
					}
				}
			}
			for _, opt := range options {
				if !contains(param.Options, opt.CoderEnvironmentValue) {
					continue
				}
				img := imageCatalog[opt.CoderEnvironmentValue]
				if img == "" || digestOf(img) != digest {
					continue
				}
				key := tpl.Name + "\x00" + v.CoderTemplateVersionID.String() + "\x00" + opt.CoderEnvironmentValue
				if seen[key] {
					continue
				}
				seen[key] = true
				t := findTemplate(&file, tpl.Name, *v.CoderTemplateID, *v.CoderTemplateVersionID)
				max := normalizeMax(opt)
				e := catalogEnvironment{Environment: opt.CoderEnvironmentValue, Label: strings.TrimSpace(env.Name), Default: opt.CoderEnvironmentValue == defaultEnv, Jupyter: envJupyter[opt.CoderEnvironmentValue], ImageDigest: "sha256:" + digest, EnvironmentVersionID: v.VersionID.String(), Pool: string(opt.Pool), GPUTypeIDs: append([]string(nil), opt.GPUTypeIDs...), MaxGPUCards: &max}
				if e.GPUTypeIDs == nil {
					e.GPUTypeIDs = []string{}
				}
				t.Environments = append(t.Environments, e)
			}
		}
	}
	for i := range file.Templates {
		sort.Slice(file.Templates[i].Environments, func(a, b int) bool {
			if file.Templates[i].Environments[a].Default != file.Templates[i].Environments[b].Default {
				return file.Templates[i].Environments[a].Default
			}
			return file.Templates[i].Environments[a].Environment < file.Templates[i].Environments[b].Environment
		})
	}
	sort.Slice(file.Templates, func(i, j int) bool { return file.Templates[i].TemplateSlug < file.Templates[j].TemplateSlug })
	raw, err := json.MarshalIndent(file, "", "  ")
	if err != nil {
		return err
	}
	tmp := out + ".tmp"
	if err := os.WriteFile(tmp, append(raw, '\n'), 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, out)
}

func digestOf(ref string) string {
	i := strings.LastIndex(ref, "@")
	if i < 0 {
		return ""
	}
	d := ref[i+1:]
	if len(d) != 71 || !strings.HasPrefix(d, "sha256:") {
		return ""
	}
	for _, c := range d[7:] {
		if !(c >= '0' && c <= '9' || c >= 'a' && c <= 'f') {
			return ""
		}
	}
	return d[7:]
}
func findEnvironment(ps []coder.RichParameter) *coder.RichParameter {
	for i := range ps {
		if ps[i].Name == "environment" {
			return &ps[i]
		}
	}
	return nil
}
func contains(xs []string, v string) bool {
	for _, x := range xs {
		if x == v {
			return true
		}
	}
	return false
}
func findTemplate(f *catalog, slug string, id, version uuid.UUID) *catalogTemplate {
	for i := range f.Templates {
		if f.Templates[i].TemplateSlug == slug {
			return &f.Templates[i]
		}
	}
	f.Templates = append(f.Templates, catalogTemplate{TemplateSlug: slug, TemplateID: id.String(), TemplateVersionID: version.String()})
	return &f.Templates[len(f.Templates)-1]
}
func normalizeMax(o model.CreationOption) int {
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
