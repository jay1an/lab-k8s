package admission

import (
	"context"
	"encoding/json"
	"testing"

	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

func r50HomeExchangeConstraints(ssd bool) decision.Constraints {
	c := r50Constraints("ready")
	c.HomeClaim = "home-alice"
	c.HomeUID, c.HomeGID = 31011, 31011
	c.VolumeClaims = []string{c.HomeClaim}
	c.PublicVolumeClaims = []string{"datasets", "models"}
	if ssd {
		c.SSD = &decision.SSDMount{Claim: "ssd-trial", OwnerID: testOwner, UID: 31011, GID: 31011, Ready: true, Status: "READY"}
		c.VolumeClaims = append(c.VolumeClaims, c.SSD.Claim)
	}
	return c
}

func r50HomeExchangeWorkload(t *testing.T, ssd bool, labels map[string]any) *Workload {
	t.Helper()
	w := r50Workload(t, "ready", "/exchange", false, labels)
	w.PodSpec.Volumes = append(w.PodSpec.Volumes,
		map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": "home-alice"}},
		map[string]any{"name": "datasets", "persistentVolumeClaim": map[string]any{"claimName": "datasets", "readOnly": true}},
		map[string]any{"name": "models", "persistentVolumeClaim": map[string]any{"claimName": "models", "readOnly": true}},
	)
	mounts := []VolumeMount{{Name: "home", MountPath: "/home/dev", ReadOnly: false},
		{Name: "datasets", MountPath: "/datasets", ReadOnly: true}, {Name: "models", MountPath: "/models", ReadOnly: true}}
	if ssd {
		w.PodSpec.Volumes = append(w.PodSpec.Volumes, map[string]any{"name": "ssd", "persistentVolumeClaim": map[string]any{"claimName": "ssd-trial"}})
		mounts = append(mounts, VolumeMount{Name: "ssd", MountPath: "/work", ReadOnly: false})
	}
	w.PodSpec.Containers[0].VolumeMounts = append(w.PodSpec.Containers[0].VolumeMounts, mounts...)
	// The SSD policy requires an explicit non-privileged security context.
	f := false
	w.PodSpec.Containers[0].SecurityContext.Privileged = &f
	return w
}

func r50HomeExchangeObject(t *testing.T, kind string, w *Workload, labels map[string]any) map[string]any {
	t.Helper()
	raw := rawR50Pod(t, w, labels)
	var pod map[string]any
	if err := json.Unmarshal(raw, &pod); err != nil {
		t.Fatal(err)
	}
	meta := pod["metadata"].(map[string]any)
	spec := pod["spec"].(map[string]any)
	switch kind {
	case "Pod":
		return pod
	case "Deployment":
		return map[string]any{"apiVersion": "apps/v1", "kind": "Deployment",
			"metadata": map[string]any{"name": "home-exchange", "namespace": testNamespace, "labels": labels},
			"spec": map[string]any{"replicas": 1, "strategy": map[string]any{"type": "Recreate"},
				"template": map[string]any{"metadata": map[string]any{"labels": labels}, "spec": spec}}}
	case "ReplicaSet":
		return map[string]any{"apiVersion": "apps/v1", "kind": "ReplicaSet",
			"metadata": map[string]any{"name": "home-exchange-rs", "namespace": testNamespace, "labels": labels,
				"ownerReferences": []any{map[string]any{"apiVersion": "apps/v1", "kind": "Deployment", "name": "ws", "uid": testWorkspace, "controller": true}}},
			"spec": map[string]any{"replicas": 1, "template": map[string]any{"metadata": map[string]any{"labels": labels}, "spec": spec}}}
	}
	_ = meta
	return nil
}

func TestR50FullHandlerHomeExchangeSSDPublicFlow(t *testing.T) {
	labels := map[string]any{
		project.StorageIDLabel: "11111111111111111111111111111111", project.ExchangeGenerationLabel: "1",
		project.OwnerIDLabel: testOwner, project.WorkspaceIDLabel: testWorkspace,
		"lab.example/build-id":       "99999999-9999-4999-8999-999999999999",
		"lab.example/reservation-id": "88888888-8888-4888-8888-888888888888",
		"lab.example/spec-revision":  "1",
	}
	for _, kind := range []string{"Deployment", "ReplicaSet", "Pod"} {
		for _, ssd := range []bool{false, true} {
			t.Run(kind+"/ssd="+map[bool]string{false: "false", true: "true"}[ssd], func(t *testing.T) {
				w := r50HomeExchangeWorkload(t, ssd, labels)
				obj := r50HomeExchangeObject(t, kind, w, labels)
				p := &fakeProvider{verdict: decision.Decision{Allow: true, Constraints: r50HomeExchangeConstraints(ssd)}}
				server, ns := newFakeAPI(t)
				defer server.Close()
				_ = ns
				client, err := kube.New(server.URL, "", nil)
				if err != nil {
					t.Fatal(err)
				}
				h := &Handler{Client: client, Decisions: p, Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime",
					ProvisionerNamespace: "lab-coder-pilot", ProvisionerServiceAccount: "coder"}
				req := requestFor(kind, obj, provisioner)
				if kind == "Pod" {
					req.Kind.Group = ""
				}
				if out := h.Review(context.Background(), req); !out.Allowed {
					t.Fatalf("valid combined %s rejected: %+v", kind, out.Status)
				}
			})
		}
	}
}

func TestR50CombinedStaticRejectsUnauthorizedForms(t *testing.T) {
	labels := map[string]any{project.StorageIDLabel: "11111111111111111111111111111111", project.ExchangeGenerationLabel: "1"}
	for _, tc := range []struct {
		name   string
		mutate func(*Workload, *decision.Constraints)
	}{
		{"no-exchange", func(_ *Workload, c *decision.Constraints) { c.Exchange = nil }},
		{"foreign-claim", func(w *Workload, c *decision.Constraints) {
			c.Exchange.Claim = "exchange-22222222222222222222222222222222"
		}},
		{"stale-generation", func(w *Workload, _ *decision.Constraints) { w.PodLabels[project.ExchangeGenerationLabel] = "0" }},
		{"wrong-subpath", func(w *Workload, _ *decision.Constraints) { w.PodSpec.Containers[0].VolumeMounts[0].SubPath = "other" }},
		{"pending", func(w *Workload, c *decision.Constraints) { c.Exchange.Phase = "pending" }},
		{"revoked", func(w *Workload, c *decision.Constraints) { c.Exchange.Phase = "revoked" }},
		{"old-template", func(w *Workload, _ *decision.Constraints) {
			w.PodSpec.Volumes = w.PodSpec.Volumes[:1]
			w.PodSpec.Containers[0].VolumeMounts = w.PodSpec.Containers[0].VolumeMounts[:1]
		}},
	} {
		t.Run(tc.name, func(t *testing.T) {
			w := r50HomeExchangeWorkload(t, false, labels)
			c := r50HomeExchangeConstraints(false)
			tc.mutate(w, &c)
			if v := StaticViolations(w, c); len(v) == 0 {
				t.Fatal("unauthorized combined workload accepted")
			}
		})
	}
}
