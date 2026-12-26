package controller

import (
	"strconv"
	"strings"

	"lab.example.org/lab-runtime/internal/davrelease"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// trustedDAVObjects returns the exact managed DAV objects that form a
// complete Deployment -> ReplicaSet -> Pod ownerReferences UID chain for the
// current ready binding. Every object is independently checked; an orphan,
// forged, revoked, missing-Uid or wrong-image object is never excluded.
func (c *Controller) trustedDAVObjects(namespaces map[string]policy.User, deployments, replicasets, pods []map[string]any) map[string]bool {
	trusted := map[string]bool{}
	if c.ExchangeDAVImage == "" {
		return trusted
	}
	for _, dep := range deployments {
		meta := nestedMap(dep, "metadata")
		namespace := stringValue(meta["namespace"])
		user, ok := namespaces[namespace]
		if !ok || !davBindingReady(user, c.ExchangeDAVImage) {
			continue
		}
		if !davDeploymentValid(dep, user, c.ExchangeDAVImage) {
			continue
		}
		depName, depUID := stringValue(meta["name"]), stringValue(meta["uid"])
		trusted[davObjectKey("deployments", namespace, dep)] = true
		for _, rs := range replicasets {
			rsMeta := nestedMap(rs, "metadata")
			if stringValue(rsMeta["namespace"]) != namespace {
				continue
			}
			ref, ok := davControllerOwner(rs, "Deployment")
			if !ok || ref.name != depName || ref.uid != depUID {
				continue
			}
			if !davReplicaSetValid(rs, user, c.ExchangeDAVImage) {
				continue
			}
			rsName, rsUID := stringValue(rsMeta["name"]), stringValue(rsMeta["uid"])
			trusted[davObjectKey("replicasets", namespace, rs)] = true
			// An idle history record cannot vouch for a running Pod.
			if desired, _ := numberValue(nestedMap(rs, "spec")["replicas"]); desired == 0 {
				continue
			}
			for _, pod := range pods {
				podMeta := nestedMap(pod, "metadata")
				if stringValue(podMeta["namespace"]) != namespace {
					continue
				}
				podRef, ok := davControllerOwner(pod, "ReplicaSet")
				if !ok || podRef.name != rsName || podRef.uid != rsUID {
					continue
				}
				if !davPodValid(pod, user, c.ExchangeDAVImage) {
					continue
				}
				trusted[davObjectKey("pods", namespace, pod)] = true
			}
		}
	}
	return trusted
}

func davIdentity(user policy.User) (string, string) {
	if user.ProjectViewID != "" {
		return user.ProjectViewID, "1"
	}
	if user.Exchange != nil {
		return user.Exchange.StorageID, strconv.FormatInt(user.Exchange.Generation, 10)
	}
	return "", ""
}

func davBindingReady(user policy.User, image string) bool {
	if user.ProjectViewID != "" {
		return image != "" && user.Validate() == nil
	}
	ex := user.Exchange
	if image == "" || ex == nil || ex.Phase != "ready" || ex.Generation < 1 || ex.StorageID == "" ||
		ex.Claim != "exchange-"+ex.StorageID || ex.PosixUID < 1000 {
		return false
	}
	return user.UserID != "" && user.Namespace == "coder-u-"+user.UserID
}

type davOwner struct{ kind, name, uid string }

func davControllerOwner(obj map[string]any, kind string) (davOwner, bool) {
	meta := nestedMap(obj, "metadata")
	refs := asSlice(meta["ownerReferences"])
	var found *davOwner
	for _, raw := range refs {
		ref, _ := raw.(map[string]any)
		if !boolValue(ref["controller"]) {
			continue
		}
		if found != nil || stringValue(ref["kind"]) != kind || stringValue(ref["apiVersion"]) != "apps/v1" {
			return davOwner{}, false
		}
		owner := davOwner{kind: stringValue(ref["kind"]), name: stringValue(ref["name"]), uid: stringValue(ref["uid"])}
		if owner.name == "" || owner.uid == "" {
			return davOwner{}, false
		}
		found = &owner
	}
	if found == nil {
		return davOwner{}, false
	}
	return *found, true
}

func davMap(v any) map[string]any { m, _ := v.(map[string]any); return m }

func davObjectKey(kind, namespace string, obj map[string]any) string {
	meta := nestedMap(obj, "metadata")
	return kind + "|" + namespace + "|" + stringValue(meta["name"]) + "|" + stringValue(meta["uid"])
}

func davLabelsValid(labels map[string]any, user policy.User) bool {
	sid, generation := davIdentity(user)
	return stringValue(labels[project.DAVAppLabel]) == project.DAVAppValue &&
		stringValue(labels[project.StorageIDLabel]) == sid &&
		stringValue(labels[project.ExchangeGenerationLabel]) == generation
}

func davDeploymentValid(dep map[string]any, user policy.User, image string) bool {
	meta := nestedMap(dep, "metadata")
	spec := nestedMap(dep, "spec")
	sid, generation := davIdentity(user)
	if stringValue(meta["namespace"]) != user.Namespace || stringValue(meta["uid"]) == "" ||
		stringValue(meta["name"]) != "exchange-dav-"+sid {
		return false
	}
	labels := davMap(meta["labels"])
	if stringValue(labels[project.DAVAppLabel]) != project.DAVAppValue ||
		stringValue(labels[project.StorageIDLabel]) != sid {
		return false
	}
	if label := stringValue(davMap(meta["annotations"])[project.ExchangeGenerationLabel]); label != "" &&
		label != generation {
		return false
	}
	if replicas, ok := numberValue(spec["replicas"]); ok && replicas != 1 {
		return false
	}
	if strategy := davMap(spec["strategy"]); stringValue(strategy["type"]) != "Recreate" {
		return false
	}
	template := davMap(spec["template"])
	templateMeta := nestedMap(template, "metadata")
	if !davLabelsValid(nestedMap(templateMeta, "labels"), user) {
		return false
	}
	return davPodSpecValid(nestedMap(template, "spec"), user, image, false)
}

func davReplicaSetValid(rs map[string]any, user policy.User, image string) bool {
	meta := nestedMap(rs, "metadata")
	if stringValue(meta["namespace"]) != user.Namespace || stringValue(meta["uid"]) == "" {
		return false
	}
	labels := davMap(meta["labels"])
	sid, _ := davIdentity(user)
	if stringValue(labels[project.DAVAppLabel]) != project.DAVAppValue ||
		stringValue(labels[project.StorageIDLabel]) != sid {
		return false
	}
	spec := nestedMap(rs, "spec")
	replicas, ok := numberValue(spec["replicas"])
	if !ok || (replicas != 0 && replicas != 1) {
		return false
	}
	if replicas == 0 {
		// Deployment keeps its prior templates for rollback. Validate the
		// owner and full template even when both replica counts are zero.
		current, known := numberValue(nestedMap(rs, "status")["replicas"])
		if !known || current != 0 {
			return false
		}
	}
	template := davMap(spec["template"])
	if !davLabelsValid(nestedMap(nestedMap(template, "metadata"), "labels"), user) {
		return false
	}
	return davPodSpecValid(nestedMap(template, "spec"), user, image, false)
}

func davPodValid(pod map[string]any, user policy.User, image string) bool {
	meta := nestedMap(pod, "metadata")
	if stringValue(meta["namespace"]) != user.Namespace || stringValue(meta["uid"]) == "" ||
		!davLabelsValid(davMap(meta["labels"]), user) {
		return false
	}
	// A real Pod may carry the scheduler's nodeName; its controller template
	// must remain free of pre-placement.
	return davPodSpecValid(nestedMap(pod, "spec"), user, image, true)
}

func davPodSpecValid(spec map[string]any, user policy.User, image string, allowScheduledNode bool) bool {
	ex := user.Exchange
	home := user.Home
	if user.ProjectViewID != "" {
		if !davBindingReady(user, image) {
			return false
		}
		binding := davrelease.Projects{ID: user.ProjectViewID, UID: *home.UID, Claim: home.Claim, Handle: home.Volume}
		return binding.Match(spec, image, allowScheduledNode, allowScheduledNode)
	}
	spec, handle, err := davrelease.Base(spec, home.Claim)
	if err != nil {
		return false
	}
	if handle != "" && (!home.Ready || !home.Initialized || home.Claim != policy.HomeClaimFor(user.UserID) ||
		home.Namespace != user.Namespace || home.StorageClass != "lab-home-longhorn" || home.Volume != handle ||
		home.UID == nil || home.GID == nil || *home.UID != ex.PosixUID || *home.GID != ex.PosixUID) {
		return false
	}
	if (!allowScheduledNode && spec["nodeName"] != nil) ||
		stringValue(nestedMap(spec, "nodeSelector")["lab.example/role"]) != "compute" {
		return false
	}
	if len(asSlice(spec["initContainers"])) != 0 || len(asSlice(spec["ephemeralContainers"])) != 0 {
		return false
	}
	if boolValue(spec["hostNetwork"]) || boolValue(spec["hostPID"]) || boolValue(spec["hostIPC"]) {
		return false
	}
	if spec["automountServiceAccountToken"] == nil || boolValue(spec["automountServiceAccountToken"]) ||
		spec["enableServiceLinks"] == nil || boolValue(spec["enableServiceLinks"]) {
		return false
	}
	ps := davMap(spec["securityContext"])
	if !boolValue(ps["runAsNonRoot"]) || !davIntEquals(ps["runAsUser"], ex.PosixUID) ||
		!davIntEquals(ps["runAsGroup"], ex.PosixUID) || !davIntEquals(ps["fsGroup"], ex.PosixUID) {
		return false
	}
	containers := asSlice(spec["containers"])
	if len(containers) != 1 {
		return false
	}
	c, _ := containers[0].(map[string]any)
	if stringValue(c["name"]) != "dav" || stringValue(c["image"]) != image || len(asSlice(c["command"])) != 0 {
		return false
	}
	expectedArgs := []string{"--listen=:8443", "--data-dir=/data", "--auth-file=/run/exchange/auth/auth.json",
		"--tls-cert=/run/exchange/tls/tls.crt", "--tls-key=/run/exchange/tls/tls.key",
		"--expected-uid=" + strconv.FormatInt(ex.PosixUID, 10), "--expected-fstype=nfs4",
		"--expected-source=" + ex.VolumeHandle}
	if len(asSlice(c["args"])) != len(expectedArgs) {
		return false
	}
	for i, arg := range asSlice(c["args"]) {
		if stringValue(arg) != expectedArgs[i] {
			return false
		}
	}
	cs := davMap(c["securityContext"])
	if cs["allowPrivilegeEscalation"] == nil || boolValue(cs["allowPrivilegeEscalation"]) ||
		cs["readOnlyRootFilesystem"] == nil || !boolValue(cs["readOnlyRootFilesystem"]) ||
		cs["runAsNonRoot"] == nil || !boolValue(cs["runAsNonRoot"]) || boolValue(cs["privileged"]) {
		return false
	}
	if cs["runAsUser"] != nil && !davIntEquals(cs["runAsUser"], ex.PosixUID) ||
		cs["runAsGroup"] != nil && !davIntEquals(cs["runAsGroup"], ex.PosixUID) {
		return false
	}
	if !davResourcesValid(c) {
		return false
	}
	if !davVolumesValid(spec, user, c) {
		return false
	}
	return true
}

func davResourcesValid(c map[string]any) bool {
	resources := davMap(c["resources"])
	requests := davMap(resources["requests"])
	limits := davMap(resources["limits"])
	cpu := stringValue(limits["cpu"])
	burst := strconv.Itoa(project.DAVBurstMilliCPU / 1000)
	return stringValue(requests["cpu"]) == "100m" && stringValue(requests["memory"]) == "128Mi" &&
		stringValue(requests["ephemeral-storage"]) == "64Mi" &&
		(cpu == "250m" || cpu == burst) && stringValue(limits["memory"]) == "256Mi" &&
		stringValue(limits["ephemeral-storage"]) == "128Mi"
}

func davVolumesValid(spec map[string]any, user policy.User, c map[string]any) bool {
	ex := user.Exchange
	volumes := asSlice(spec["volumes"])
	if len(volumes) != 3 {
		return false
	}
	want := map[string]string{
		"exchange": ex.Claim,
		"auth":     "exchange-dav-auth-" + ex.StorageID,
		"tls":      "exchange-dav-tls-" + ex.StorageID,
	}
	seen := map[string]bool{}
	for _, raw := range volumes {
		v, _ := raw.(map[string]any)
		name := stringValue(v["name"])
		expected, ok := want[name]
		if !ok || seen[name] {
			return false
		}
		seen[name] = true
		if name == "exchange" {
			if stringValue(nestedMap(v, "persistentVolumeClaim")["claimName"]) != expected {
				return false
			}
		} else if stringValue(nestedMap(v, "secret")["secretName"]) != expected {
			return false
		}
	}
	mounts := asSlice(c["volumeMounts"])
	if len(mounts) != 3 {
		return false
	}
	wantMounts := map[string]struct {
		path     string
		readOnly bool
		sub      string
	}{
		"exchange": {"/data", false, "files"},
		"auth":     {"/run/exchange/auth", true, ""},
		"tls":      {"/run/exchange/tls", true, ""},
	}
	seenMounts := map[string]bool{}
	for _, raw := range mounts {
		m, _ := raw.(map[string]any)
		name := stringValue(m["name"])
		expected, ok := wantMounts[name]
		if !ok || seenMounts[name] {
			return false
		}
		seenMounts[name] = true
		if stringValue(m["mountPath"]) != expected.path || boolValue(m["readOnly"]) != expected.readOnly ||
			stringValue(m["subPath"]) != expected.sub || stringValue(m["subPathExpr"]) != "" {
			return false
		}
	}
	return len(seen) == 3 && len(seenMounts) == 3
}

func davIntEquals(v any, want int64) bool {
	n, ok := numberValue(v)
	return ok && n == want
}

func numberValue(v any) (int64, bool) {
	switch value := v.(type) {
	case int:
		return int64(value), true
	case int64:
		return value, true
	case float64:
		if value != float64(int64(value)) {
			return 0, false
		}
		return int64(value), true
	case string:
		n, err := strconv.ParseInt(strings.TrimSpace(value), 10, 64)
		return n, err == nil
	}
	return 0, false
}

func boolValue(v any) bool {
	b, ok := v.(bool)
	return ok && b
}
