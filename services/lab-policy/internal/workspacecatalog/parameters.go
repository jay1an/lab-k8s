// Package workspacecatalog checks Coder's public parameters at generation
// and readback. Pool availability and the signed-in user's limits are separate.
package workspacecatalog

import (
	"slices"
	"strconv"

	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
)

type Parameters map[string]coder.RichParameter

func Inspect(params []coder.RichParameter) Parameters {
	fields := make(Parameters, len(params))
	for _, p := range params {
		if _, seen := fields[p.Name]; seen || p.Name == "" {
			return nil
		}
		fields[p.Name] = p
	}
	return fields
}

func (fields Parameters) Has(name, value string) bool {
	param := fields[name]
	return value != "" && param.Type == "string" && slices.Contains(param.Options, value)
}

// Allows checks every card count the direct creation form can send, including
// intermediate values. Unmanaged templates continue to use Coder's own form.
func (fields Parameters) Allows(slug string, option model.CreationOption) bool {
	if slug == "" || slug != option.TemplateSlug || !fields.Has("environment", option.CoderEnvironmentValue) {
		return false
	}
	profile, managed := model.InteractiveProfile(slug)
	if !managed {
		return true
	}
	if !profile.Accepts(option) {
		return false
	}
	if fields["cpu"].Name == "" || fields["memory"].Name == "" || !fields.Has("host", "auto") {
		return false
	}
	if option.Pool == model.PoolCPU {
		return fields.Has("gpu_count", "0")
	}
	if len(option.GPUTypeIDs) != 1 || !fields.Has("gpu_type_id", option.GPUTypeIDs[0]) {
		return false
	}
	for i := 1; i <= option.CardLimit(); i++ {
		if !fields.Has("gpu_count", strconv.Itoa(i)) {
			return false
		}
	}
	return true
}
