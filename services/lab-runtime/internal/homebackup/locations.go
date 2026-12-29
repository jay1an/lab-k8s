package homebackup

import (
	"context"
	"errors"
	"fmt"
	"slices"
	"strings"
	"time"

	"lab.example.org/lab-runtime/internal/id"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Location deliberately has no usage or backup fields. A current replica
// cannot make an old workspace disk-usage sample look current.
type Location struct {
	OwnerID    string    `json:"owner_id"`
	Volume     string    `json:"volume_name"`
	Kind       string    `json:"backend_kind"`
	ObservedAt time.Time `json:"observed_at"`
	Placement  struct {
		Kind  string        `json:"kind"`
		Nodes []ReplicaNode `json:"nodes"`
	} `json:"location"`
}

type ReplicaNode struct {
	Name     string `json:"name"`
	DiskPath string `json:"disk_path"`
}

type LocationCollector struct {
	Reader interface {
		ListObjects(context.Context, kube.Resource, string, string) ([]map[string]any, error)
	}
	Reporter interface {
		ReportLocation(context.Context, Location) error
	}
	LonghornNamespace string
}

type objectsByName map[kube.NamespacedName]map[string]any

func (c *LocationCollector) index(ctx context.Context, resource kube.Resource, namespace, selector string) (objectsByName, error) {
	rows, err := c.Reader.ListObjects(ctx, resource, namespace, selector)
	if err != nil {
		return nil, fmt.Errorf("cannot list %s", resource.Plural)
	}
	out := make(objectsByName, len(rows))
	for _, obj := range rows {
		name := kube.NamespacedName{
			Namespace: stringAt(obj, "metadata", "namespace"),
			Name:      stringAt(obj, "metadata", "name"),
		}
		if name.Name == "" || stringAt(obj, "metadata", "uid") == "" || out[name] != nil ||
			(resource == homePVCResource && name.Namespace == "") ||
			(resource == homePVResource && name.Namespace != "") ||
			(namespace != "" && name.Namespace != namespace) {
			return nil, fmt.Errorf("ambiguous %s inventory", resource.Plural)
		}
		out[name] = obj
	}
	return out, nil
}

// A retained PV and its CSI handle need not have the same name. Use the
// actual claimRef and Longhorn Volume UID, never a prefix or an attach node.
type locationInventory struct {
	namespace            string
	claims, pvs, volumes objectsByName
	replicas             map[string][]map[string]any
}

// Read four complete collections once for the whole pass.
func (c *LocationCollector) readInventory(ctx context.Context) (locationInventory, error) {
	var data locationInventory
	ns := c.LonghornNamespace
	if ns == "" {
		ns = "longhorn-system"
	}
	data.namespace = ns
	var err error
	data.claims, err = c.index(ctx, homePVCResource, "", project.ManagedByLabel+"="+project.ManagedByValue)
	if err != nil {
		return data, err
	}
	data.pvs, err = c.index(ctx, homePVResource, "", "")
	if err != nil {
		return data, err
	}
	data.volumes, err = c.index(ctx, longhornVolResource, ns, "")
	if err != nil {
		return data, err
	}
	replicas, err := c.index(ctx, kube.GroupVersion("longhorn.io", "v1beta2", "replicas"), ns, "")
	if err != nil {
		return data, err
	}
	data.replicas = make(map[string][]map[string]any)
	for _, r := range replicas {
		name := stringAt(r, "spec", "volumeName")
		if name == "" {
			return data, errors.New("replica missing its volume")
		}
		data.replicas[name] = append(data.replicas[name], r)
	}
	return data, nil
}

// replicaNode accepts a detached disk with a stopped replica. A failed,
// rebuilding or migrating replica must not refresh a previous good location.
func replicaNode(r, v map[string]any) (ReplicaNode, bool) {
	var empty ReplicaNode
	refs, _ := nestedValue(r, "metadata", "ownerReferences").([]any)
	if len(refs) != 1 || nestedValue(r, "metadata", "deletionTimestamp") != nil {
		return empty, false
	}
	ref, _ := refs[0].(map[string]any)
	handle := stringAt(v, "metadata", "name")
	if ref["kind"] != "Volume" || ref["apiVersion"] != "longhorn.io/v1beta2" ||
		ref["name"] != handle || ref["uid"] != stringAt(v, "metadata", "uid") ||
		stringAt(r, "metadata", "labels", "longhornvolume") != handle {
		return empty, false
	}
	spec := nestedStringMap(r, "spec")
	node := stringAt(spec, "nodeID")
	disk := stringAt(spec, "diskID")
	path := stringAt(spec, "diskPath")
	if node == "" || disk == "" || path != "/data/longhorn" || strings.ContainsAny(node, " /\n\r\t") ||
		stringAt(r, "metadata", "labels", "longhornnode") != node ||
		stringAt(r, "metadata", "labels", "longhorndiskuuid") != disk ||
		spec["active"] != true || spec["evictionRequested"] != false || spec["failedAt"] != "" {
		return empty, false
	}
	if _, err := time.Parse(time.RFC3339, stringAt(spec, "healthyAt")); err != nil {
		return empty, false
	}
	state := stringAt(v, "status", "state")
	replica := stringAt(r, "status", "currentState")
	health := stringAt(v, "status", "robustness")
	online := state == "attached" && replica == "running" && health == "healthy"
	offline := state == "detached" && replica == "stopped" && (health == "unknown" || health == "healthy")
	if !online && !offline {
		return empty, false
	}
	return ReplicaNode{Name: node, DiskPath: path}, true
}

func (data locationInventory) locate(user policy.User, observed time.Time) (Location, bool) {
	var result Location
	h := user.Home
	if !id.Valid(user.UserID) || !h.Ready || !h.Initialized || h.BackendKind != "longhorn" ||
		h.StorageClass != homeClass || h.CSIDriver != "driver.longhorn.io" || h.Namespace != user.Namespace || h.Volume == "" {
		return result, false
	}
	claim := data.claims[kube.NamespacedName{Namespace: user.Namespace, Name: h.Claim}]
	pv := data.pvs[kube.NamespacedName{Name: h.Volume}]
	handle := stringAt(pv, "spec", "csi", "volumeHandle")
	vol := data.volumes[kube.NamespacedName{Namespace: data.namespace, Name: handle}]
	target := ScanTarget{OwnerID: user.UserID, Namespace: user.Namespace, Claim: h.Claim}
	if stringAt(claim, "metadata", "labels", project.ManagedByLabel) != project.ManagedByValue ||
		checkHomeIdentity(target, claim, pv, vol) != nil ||
		stringAt(vol, "spec", "migrationNodeID") != "" || nestedValue(vol, "status", "restoreRequired") == true {
		return result, false
	}
	replicas := data.replicas[handle]
	if len(replicas) == 0 || nestedValue(vol, "spec", "numberOfReplicas") != float64(len(replicas)) {
		return result, false
	}
	nodes := make([]ReplicaNode, 0, len(replicas))
	for _, r := range replicas {
		node, ok := replicaNode(r, vol)
		if !ok || slices.Contains(nodes, node) {
			return result, false
		}
		nodes = append(nodes, node)
	}
	slices.SortFunc(nodes, func(a, b ReplicaNode) int { return strings.Compare(a.Name, b.Name) })
	result.OwnerID = user.UserID
	result.Volume = h.Volume
	result.ObservedAt = observed
	result.Kind = "longhorn"
	result.Placement.Kind = result.Kind
	result.Placement.Nodes = nodes
	return result, true
}

// A single changing disk or rejected report must not starve other owners.
// Log only totals. Keep previous timestamps when evidence is incomplete.
func (c *LocationCollector) collect(ctx context.Context, users []policy.User, observed time.Time) error {
	if len(users) == 0 {
		return nil
	}
	if c.Reader == nil || c.Reporter == nil || observed.IsZero() {
		return errors.New("location observer is not configured")
	}
	data, err := c.readInventory(ctx)
	if err != nil {
		return err
	}
	skipped, rejected := 0, 0
	for _, u := range users {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		result, ok := data.locate(u, observed)
		if !ok {
			skipped++
			continue
		}
		// Leave the rest of the round available after a stalled response.
		attempt, cancel := context.WithTimeout(ctx, 3*time.Second)
		err := c.Reporter.ReportLocation(attempt, result)
		cancel()
		if err != nil {
			rejected++
		}
	}
	if skipped+rejected != 0 {
		return fmt.Errorf("Home locations unconfirmed: %d changing bindings, %d failed reports", skipped, rejected)
	}
	return nil
}
