package training

import (
	"context"
	"crypto/sha256"
	"fmt"
	"path"
	"slices"
	"strings"

	"lab.example.org/lab-runtime/internal/exchangevolume"
	"lab.example.org/lab-runtime/internal/exchangevolume/binding"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

func validSources(p Plan) bool {
	s := p.Spec
	if s.ProjectSource == policy.ExampleSource {
		return !s.SingleFile && validExample(s) && p.Exchange == nil && len(p.Claims) == 0
	}
	if (s.ProjectSource != "" && s.ProjectSource != policy.ExchangeSource) ||
		(s.InputSource != "" && (s.Input == "" || s.InputSource != policy.ExchangeSource && !s.PublicInput())) {
		return false
	}
	if s.PublicInput() && !slices.Contains(p.Claims, s.InputSource) {
		return false
	}
	if s.SingleFile && (s.Script != path.Base(s.Project) || s.Requirements ||
		s.ProjectSource == s.InputSource && (s.Input == s.Project || strings.HasPrefix(s.Input, s.Project+"/"))) {
		return false
	}
	if strings.HasPrefix(s.Input, s.Project+"/") && s.InputSource == s.ProjectSource {
		entry := s.Project + "/" + s.Script
		if entry == s.Input || strings.HasPrefix(entry, s.Input+"/") {
			return false
		}
	}
	if s.InputSource != policy.ExchangeSource && s.ProjectSource != policy.ExchangeSource {
		return p.Exchange == nil
	}
	e := p.Exchange
	return e != nil && binding.ValidateName(e.StorageID, e.Claim()) == nil &&
		e.Generation > 0 && ValidID(e.PVCUID) && e.VolumeHandle == "pvc-"+e.PVCUID && e.VolumeHandle != p.Volume
}

// CheckHome pins the Home PVC and, when requested, the approved exchange
// volume. Rechecked at Job creation, unsuspension and Pod admission.
func CheckHome(ctx context.Context, c *kube.Client, p Plan) error {
	if !Valid(p) {
		return fmt.Errorf("invalid training identity")
	}
	name := policy.HomeClaimFor(p.Owner)
	claim, found, err := c.GetObject(ctx, kube.Core("persistentvolumeclaims"), Namespace(p), name)
	if err != nil || !found {
		return fmt.Errorf("personal volume unavailable")
	}
	spec := field(claim, "spec")
	modes, _ := spec["accessModes"].([]any)
	if metadata(claim)["deletionTimestamp"] != nil || metadata(claim)["namespace"] != Namespace(p) || metadata(claim)["name"] != name ||
		spec["storageClassName"] != "lab-home-longhorn" || spec["volumeName"] != p.Volume || !matchesHome(ctx, c, p, claim) ||
		field(claim, "status")["phase"] != "Bound" || len(modes) != 1 || modes[0] != "ReadWriteMany" {
		return fmt.Errorf("personal volume changed")
	}
	if e := p.Exchange; e != nil {
		return exchangevolume.Verify(ctx, c, Namespace(p), p.Owner, &policy.ExchangeProjection{
			Phase: "ready", StorageID: e.StorageID, Claim: e.Claim(), PVCUID: e.PVCUID, VolumeHandle: e.VolumeHandle,
			Generation: e.Generation, PosixUID: int64(p.UID), CapacityBytes: policy.ExchangeCapacityBytes,
		})
	}
	return nil
}

func validHomePin(p Plan) bool {
	if strings.HasPrefix(p.Volume, "pvc-") {
		return p.RetainedPin == ""
	}
	return digest.MatchString(p.RetainedPin)
}

func matchesHome(ctx context.Context, c *kube.Client, p Plan, claim obj) bool {
	if p.RetainedPin == "" {
		return "pvc-"+UID(claim) == p.Volume
	}
	volume, ok, err := c.GetObject(ctx, kube.Core("persistentvolumes"), "", p.Volume)
	if err != nil || !ok {
		return false
	}
	spec := field(volume, "spec")
	ref, csi := field(spec, "claimRef"), field(spec, "csi")
	modes, _ := spec["accessModes"].([]any)
	labels := field(metadata(volume), "labels")
	handle := str(csi, "volumeHandle")
	return ValidID(UID(claim)) && ValidID(UID(volume)) && metadata(volume)["deletionTimestamp"] == nil &&
		metadata(volume)["name"] == p.Volume && field(volume, "status")["phase"] == "Bound" &&
		field(metadata(claim), "labels")[Owner] == p.Owner && labels[Owner] == p.Owner && labels["lab.example/r34-canonical"] == "true" &&
		ref["name"] == policy.HomeClaimFor(p.Owner) && ref["namespace"] == Namespace(p) && ref["uid"] == UID(claim) &&
		spec["storageClassName"] == "lab-home-longhorn" && spec["persistentVolumeReclaimPolicy"] == "Retain" &&
		len(modes) == 1 && modes[0] == "ReadWriteMany" && csi["driver"] == "driver.longhorn.io" && handle != "" &&
		p.RetainedPin == fmt.Sprintf("%x", sha256.Sum256([]byte(UID(claim)+"|"+UID(volume)+"|"+handle)))
}
