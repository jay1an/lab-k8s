package controller

import (
	"context"
	"fmt"
	"strconv"

	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// One fresh, label-scoped read can replace named GETs only for namespaces
// confirmed on the previous pass. Absence, new owners, revocation and any
// version drift always take the normal per-user revision check.
func (p *projectionPass) readStableNamespaces(ctx context.Context, users []policy.User) {
	if len(p.prior) == 0 {
		return
	}
	candidates := make(map[string]*policy.User)
	for i := range users {
		u := &users[i]
		if !u.NamespaceReady || u.Status != desired.StatusActive || u.Namespace != desired.Namespace(u.UserID) ||
			(u.Exchange != nil && u.Exchange.Phase != "ready") || personalScheduleEnabled(*u) {
			continue
		}
		key := projectionKey{project.NamespaceResource, kube.NamespacedName{Name: u.Namespace}}
		if p.prior[key].version.Valid() {
			candidates[u.Namespace] = u
		}
	}
	if len(candidates) < 2 {
		return
	}
	rows := listForPass(ctx, p, project.NamespaceResource, func(ctx context.Context) ([]map[string]any, error) {
		return p.client.ListObjects(ctx, project.NamespaceResource, "", project.ManagedByLabel+"="+project.ManagedByValue)
	})
	live := make(map[string]map[string]any)
	seen := make(map[string]bool)
	for _, obj := range rows {
		m := nestedMap(obj, "metadata")
		name := stringValue(m["name"])
		if name == "" || seen[name] {
			p.failedLists = append(p.failedLists, project.NamespaceResource.Plural)
			return
		}
		seen[name] = true
		u, ok := candidates[name]
		if !ok {
			continue
		}
		key := projectionKey{project.NamespaceResource, kube.NamespacedName{Name: name}}
		labels := nestedMap(m, "labels")
		annotations := nestedMap(m, "annotations")
		if labels[project.ManagedByLabel] == project.ManagedByValue && labels[project.OwnerIDLabel] == u.UserID &&
			annotations[project.RevisionAnno] == strconv.FormatInt(u.Revision, 10) &&
			kube.VersionAt(obj, key.id) == p.prior[key].version {
			live[name] = obj
		}
	}
	p.stableNamespaces = live
}

// A batch result must never authorize a write. Obtain the current object
// before the first mutation for this user and retry if it changed in between.
func (p *projectionPass) confirmBeforeWrite(ctx context.Context, namespace map[string]any) error {
	name := stringValue(nestedMap(namespace, "metadata")["name"])
	prior, ok := p.stableNamespaces[name]
	if !ok {
		return nil
	}
	live, found, err := p.client.GetObject(ctx, project.NamespaceResource, "", name)
	if err != nil {
		return fmt.Errorf("refresh namespace: %w", err)
	}
	id := kube.NamespacedName{Name: name}
	if !found || kube.VersionAt(live, id) != kube.VersionAt(prior, id) {
		return fmt.Errorf("namespace %s changed during reconciliation", name)
	}
	delete(p.stableNamespaces, name)
	return nil
}
