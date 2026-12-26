package httpapi

import (
	"context"
	"sort"
	"strings"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/coder"
)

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
