package controller

import (
	"context"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"maps"
	"slices"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

// Each successful projection proves only one desired body on one concrete
// API object. These records never cross process restarts or live in labels.
type projectionKey struct {
	resource kube.Resource
	id       kube.NamespacedName
}

type projectionProof struct {
	version kube.ObjectVersion
	digest  [sha256.Size]byte
}

type projectionProofs map[projectionKey]projectionProof

// One reconciliation owns the lists. A later pass must read new versions
// even if Policy has not changed. No version shortcut applies to
// storage binding, observation, suspension, offboarding or the Policy heartbeat.
type projectionPass struct {
	client            *kube.Client
	prior, confirmed  projectionProofs
	stableNamespaces  map[string]map[string]any
	current           map[kube.Resource]map[kube.NamespacedName]kube.ObjectVersion
	failedLists       []string
	listBudget        time.Duration
	writes, unchanged int64
}

func newProjectionPass(client *kube.Client, prior projectionProofs) *projectionPass {
	return &projectionPass{
		client: client, prior: prior, confirmed: make(projectionProofs, len(prior)),
		current:    make(map[kube.Resource]map[kube.NamespacedName]kube.ObjectVersion),
		listBudget: time.Second,
	}
}

// Only declared resources can use this optimization. The static SSD
// volume path, in particular, keeps its existing validation and write rules.
func projectionSelector(resource kube.Resource) (labels, fields string) {
	switch resource {
	case project.QuotaResource, project.LimitRangeResource, project.RoleBindingResource,
		project.NetworkPolicyRes, project.PVClaimResource:
		return project.ManagedByLabel + "=" + project.ManagedByValue, ""
	case project.ServiceAccountRes:
		return "", "metadata.name=default"
	}
	return "", ""
}

// All optional inventories share one budget per pass. A missing or
// unsupported inventory returns nil, never proof that an object is absent.
// The mandatory named read or write keeps its own timeout.
func listForPass[T any](ctx context.Context, p *projectionPass, r kube.Resource, read func(context.Context) (T, error)) T {
	start := time.Now()
	limited, cancel := context.WithTimeout(ctx, p.listBudget)
	defer cancel()
	result, err := read(limited)
	p.listBudget -= time.Since(start)
	if err != nil {
		p.failedLists = append(p.failedLists, r.Plural)
		var empty T
		return empty
	}
	return result
}

func (p *projectionPass) version(ctx context.Context, key projectionKey, namespace map[string]any) kube.ObjectVersion {
	if key.resource == project.NamespaceResource {
		return kube.VersionAt(namespace, key.id)
	}
	if versions, loaded := p.current[key.resource]; loaded {
		return versions[key.id]
	}
	labels, fields := projectionSelector(key.resource)
	if labels == "" && fields == "" {
		return kube.ObjectVersion{}
	}
	versions := listForPass(ctx, p, key.resource, func(ctx context.Context) (map[kube.NamespacedName]kube.ObjectVersion, error) {
		return p.client.ListVersions(ctx, key.resource, labels, fields)
	})
	p.current[key.resource] = versions
	return versions[key.id]
}

func (p *projectionPass) apply(ctx context.Context, proofs projectionProofs, namespace map[string]any, obj project.Object) error {
	key := projectionKey{obj.Resource, kube.NamespacedName{Namespace: obj.Namespace, Name: obj.Name}}
	body, err := json.Marshal(obj.Body)
	if err != nil {
		return fmt.Errorf("encode projection: %w", err)
	}
	digest := sha256.Sum256(body)
	if prior, ok := p.prior[key]; ok && prior.digest == digest && prior.version.Valid() && prior.version == p.version(ctx, key, namespace) {
		proofs[key] = prior
		p.unchanged++
		return nil
	}
	if err := p.confirmBeforeWrite(ctx, namespace); err != nil {
		return err
	}
	var live map[string]any
	if obj.Resource == project.ServiceAccountRes {
		if obj.Name != "default" || len(obj.Body) != 1 || obj.Body["automountServiceAccountToken"] != false {
			return fmt.Errorf("unexpected service account projection")
		}
		live, err = p.client.PatchObject(ctx, obj.Resource, obj.Namespace, obj.Name, obj.Body)
	} else {
		live, err = p.client.ApplyObject(ctx, project.FieldManager, obj.Resource, obj.Namespace, obj.Name, obj.Body)
	}
	if err != nil {
		return err
	}
	p.writes++
	version := kube.VersionAt(live, key.id)
	if obj.Resource == project.ServiceAccountRes && len(live) > 0 && live["automountServiceAccountToken"] != false {
		return fmt.Errorf("API did not confirm disabled token mounting")
	}
	if version.Valid() {
		proofs[key] = projectionProof{version: version, digest: digest}
	}
	return nil
}

func (p *projectionPass) confirm(user projectionProofs) {
	maps.Copy(p.confirmed, user)
}

func (c *Controller) recordProjections(p *projectionPass) {
	slices.Sort(p.failedLists)
	c.mu.Lock()
	changed := !slices.Equal(c.failedVersionLists, p.failedLists)
	c.failedVersionLists = p.failedLists
	c.projections = p.confirmed
	c.stats.ProjectionWrites += p.writes
	c.stats.ProjectionUnchanged += p.unchanged
	c.stats.VersionListFailures += int64(len(p.failedLists))
	c.mu.Unlock()
	if changed && len(p.failedLists) > 0 {
		c.logger().Warn("metadata unavailable, using individual checks or writes", "resources", p.failedLists)
	} else if changed {
		c.logger().Info("projection metadata reads recovered")
	}
}
