package homegrace

import (
	"reflect"

	"lab.example.org/lab-runtime/internal/id"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// One stable name per namespace. The reference asks the attach/detach
// controller to keep its CSI connection. No volumeMounts, volumeDevices,
// service links, credentials, or GPU. GC is independent of Runtime uptime.
func (b Binding) Pod() object {
	if !b.valid() {
		return nil
	}
	budget := object{"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "1Mi"}
	return object{
		"apiVersion": "v1", "kind": "Pod",
		"metadata": object{
			"name": Name, "namespace": policy.NamespaceFor(b.Owner),
			"labels":          object{Label: "true", pvcLabel: b.PVCUID, project.ManagedByLabel: project.ManagedByValue, project.OwnerIDLabel: b.Owner},
			"ownerReferences": []any{object{"apiVersion": "v1", "kind": "Pod", "name": b.Parent, "uid": b.UID}},
		},
		"spec": object{
			"priorityClassName":            "lab-batch",
			"automountServiceAccountToken": false, "enableServiceLinks": false,
			"nodeSelector":  object{"lab.example/role": "compute", "kubernetes.io/hostname": b.Node},
			"restartPolicy": "Never", "terminationGracePeriodSeconds": float64(Seconds + 4), "activeDeadlineSeconds": float64(86400),
			"securityContext": object{"runAsNonRoot": true, "runAsUser": float64(65532), "runAsGroup": float64(65532), "seccompProfile": object{"type": "RuntimeDefault"}},
			"volumes":         []any{object{"name": "home", "persistentVolumeClaim": object{"claimName": policy.HomeClaimFor(b.Owner), "readOnly": true}}},
			"containers": []any{object{
				"name": "grace", "image": Image, "imagePullPolicy": "Never",
				"command":         []any{"/usr/bin/sleep", "2147483647"},
				"lifecycle":       object{"preStop": object{"sleep": object{"seconds": float64(Seconds)}}},
				"securityContext": object{"allowPrivilegeEscalation": false, "readOnlyRootFilesystem": true, "capabilities": object{"drop": []any{"ALL"}}},
				"resources":       object{"requests": budget, "limits": budget},
			}},
		},
	}
}

func defaults(spec object) {
	spec["dnsPolicy"] = "ClusterFirst"
	spec["schedulerName"] = "default-scheduler"
	spec["serviceAccountName"] = "default"
	spec["serviceAccount"] = "default"
	spec["priority"] = float64(-10)
	spec["preemptionPolicy"] = "Never"
	spec["tolerations"] = []any{
		object{"key": "node.kubernetes.io/not-ready", "effect": "NoExecute", "operator": "Exists", "tolerationSeconds": float64(300)},
		object{"key": "node.kubernetes.io/unreachable", "effect": "NoExecute", "operator": "Exists", "tolerationSeconds": float64(300)},
	}
	c := list(spec, "containers")[0].(object)
	c["terminationMessagePath"] = "/dev/termination-log"
	c["terminationMessagePolicy"] = "File"
}

// Accept only the complete fixed contract, including scheduler and API
// defaults. Only a typed Pod LIST may omit TypeMeta or contain a bound node.
func Match(p object, owner string, fromList bool) (Binding, bool) {
	bad := Binding{}
	m, spec := obj(p, "metadata"), obj(p, "spec")
	if m["name"] != Name || m["namespace"] != policy.NamespaceFor(owner) || m["generateName"] != nil ||
		m["finalizers"] != nil || len(list(m, "ownerReferences")) != 1 {
		return bad, false
	}
	if p["apiVersion"] != "v1" || p["kind"] != "Pod" {
		if !fromList || p["apiVersion"] != nil || p["kind"] != nil {
			return bad, false
		}
	}
	if fromList && !id.Valid(str(m, "uid")) {
		return bad, false
	}
	if !fromList && (m["deletionTimestamp"] != nil || m["annotations"] != nil) {
		return bad, false
	}
	for k := range obj(m, "annotations") {
		switch k {
		case "cni.projectcalico.org/containerID", "cni.projectcalico.org/podIP", "cni.projectcalico.org/podIPs":
		default:
			return bad, false
		}
	}
	ref, _ := list(m, "ownerReferences")[0].(object)
	b := Binding{owner, str(obj(m, "labels"), pvcLabel), str(ref, "name"), str(ref, "uid"), str(obj(spec, "nodeSelector"), "kubernetes.io/hostname")}
	want := b.Pod()
	meta := obj(want, "metadata")
	if want == nil || !reflect.DeepEqual(m["labels"], meta["labels"]) || !reflect.DeepEqual(m["ownerReferences"], meta["ownerReferences"]) {
		return bad, false
	}
	expected := obj(want, "spec")
	defaults(expected)
	if fromList && spec["nodeName"] != nil {
		expected["nodeName"] = b.Node
	}
	if !reflect.DeepEqual(spec, expected) {
		return bad, false
	}
	return b, true
}
