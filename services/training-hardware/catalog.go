package hardware

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"regexp"
	"slices"
	"strings"
)

// Requests from before the hardware API and their accounting records refer
// to this specific pair. Never reinterpret those records by list position.
const (
	LegacyType         = "tesla-t4-16gb"
	DefaultEnvironment = "pytorch-2.7.1-cu128"
	MaxCards           = 8 // per training Job, also constrained by the DB and HTTP schema
)

//go:embed catalog.json
var approved []byte

var catalog = mustLoad(approved)

// Profiles returns a copy in preference order, one entry per tested pair.
func Profiles() []TrainingProfile { return slices.Clone(catalog) }

func mustLoad(data []byte) []TrainingProfile {
	ps, err := decode(data)
	if err != nil {
		panic(fmt.Errorf("embedded training hardware: %w", err))
	}
	return ps
}

func decode(data []byte) ([]TrainingProfile, error) {
	var profiles []TrainingProfile
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&profiles); err != nil {
		return nil, err
	}
	if dec.Decode(new(any)) != io.EOF {
		return nil, fmt.Errorf("trailing catalogue data")
	}

	// A type identifies actual hardware, not a particular job limit. One
	// environment must name exactly one software stack, so CPU preparation
	// and automatic GPU selection always use the same image.
	models := map[string]device{}
	environments := map[string]software{}
	images := map[string]string{}
	pairs := map[[2]string]bool{}
	legacy := false
	for i, p := range profiles {
		if err := p.validate(); err != nil {
			return nil, fmt.Errorf("entry %d: %w", i+1, err)
		}
		key := [2]string{p.GPUTypeID, p.Environment}
		if pairs[key] {
			return nil, fmt.Errorf("duplicate pair %v", key)
		}
		pairs[key] = true
		d := device{p.GPUTier, p.Product, p.NodeModel, p.Compute, p.NominalGiB, p.VisibleMiB}
		if previous, ok := models[p.GPUTypeID]; ok && previous != d {
			return nil, fmt.Errorf("inconsistent GPU type %s", p.GPUTypeID)
		}
		for id, other := range models {
			if id != p.GPUTypeID && (strings.EqualFold(other.product, d.product) || other.label == d.label) {
				return nil, fmt.Errorf("ambiguous device or label for %s and %s", id, p.GPUTypeID)
			}
		}
		models[p.GPUTypeID] = d
		stack := software{p.ImageDigest, p.Python, p.Torch, p.CUDA, p.CuDNN}
		if previous, ok := environments[p.Environment]; ok && previous != stack {
			return nil, fmt.Errorf("inconsistent environment %s", p.Environment)
		}
		if other, ok := images[p.ImageDigest]; ok && other != p.Environment {
			return nil, fmt.Errorf("image already registered as %s", other)
		}
		environments[p.Environment], images[p.ImageDigest] = stack, p.Environment
		legacy = legacy || p.legacy()
	}
	if !legacy {
		return nil, fmt.Errorf("missing original single-card environment")
	}
	return profiles, nil
}

type device struct {
	tier, product, label, compute string
	nominal, visible              int
}
type software struct{ digest, python, torch, cuda, cudnn string }

var (
	identifier  = regexp.MustCompile(`^[a-z0-9][a-z0-9.+_-]{0,95}$`)
	productName = regexp.MustCompile(`^[[:alnum:]][[:alnum:]() .+_/-]{0,95}$`)
	label       = regexp.MustCompile(`^[a-zA-Z0-9]([a-zA-Z0-9_.-]{0,61}[a-zA-Z0-9])?$`)
	digest      = regexp.MustCompile(`^sha256:[a-f0-9]{64}$`)
	version     = regexp.MustCompile(`^[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}$`)
)

func (p TrainingProfile) legacy() bool {
	return p.GPUTypeID == LegacyType && p.GPUTier == "standard" && p.Environment == DefaultEnvironment
}

func (p TrainingProfile) validate() error {
	if !identifier.MatchString(p.GPUTypeID) || !identifier.MatchString(p.Environment) ||
		(p.GPUTier != "standard" && p.GPUTier != "premium") {
		return fmt.Errorf("invalid type, tier or environment")
	}
	if !productName.MatchString(p.Product) || p.Product != strings.TrimSpace(p.Product) ||
		!label.MatchString(p.NodeModel) || level(p.Compute) == 0 {
		return fmt.Errorf("invalid product, node model or compute capability")
	}
	if p.MaxCards < 1 || p.MaxCards > MaxCards || p.NominalGiB < 1 || p.NominalGiB > 1024 ||
		p.VisibleMiB < 1 || p.VisibleMiB > p.NominalGiB*1024 {
		return fmt.Errorf("invalid card limit or visible memory")
	}
	// Jobs start /opt/py313/bin/python. Accept only images with that ABI
	// and the corresponding PyTorch CUDA build until the launcher changes.
	torch, suffix, ok := strings.Cut(p.Torch, "+cu")
	if !digest.MatchString(p.ImageDigest) || !version.MatchString(p.Python) || !strings.HasPrefix(p.Python, "3.13.") ||
		!version.MatchString(p.CuDNN) || level(p.CUDA) == 0 || !ok || !version.MatchString(torch) ||
		suffix != strings.ReplaceAll(p.CUDA, ".", "") {
		return fmt.Errorf("invalid training image or software versions")
	}
	return nil
}
