package admission

import (
	"context"
	"encoding/json"
	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"
)

func r31JHomeName() string { return "home-585608cacffb4ccda426cec3c4d5dd6e" }

func r31JSpec(public bool) map[string]any {
	s := homeClaimSpec(r31JHomeName())
	s["securityContext"].(map[string]any)["runAsUser"] = int64(31031)
	s["securityContext"].(map[string]any)["runAsGroup"] = int64(31031)
	s["securityContext"].(map[string]any)["fsGroup"] = int64(31031)
	securityOf(s)["runAsUser"] = int64(31031)
	securityOf(s)["runAsGroup"] = int64(31031)
	containerOf(s)["volumeMounts"] = []any{map[string]any{"name": "home", "mountPath": "/home/user"}}
	if public {
		s["volumes"] = append(s["volumes"].([]any), map[string]any{"name": "models", "persistentVolumeClaim": map[string]any{"claimName": "models", "readOnly": true}})
		containerOf(s)["volumeMounts"] = append(containerOf(s)["volumeMounts"].([]any), map[string]any{"name": "models", "mountPath": "/models", "readOnly": true})
	}
	return s
}

func r31JProvider(t *testing.T) (decision.Provider, *int) {
	t.Helper()
	raw, err := os.ReadFile(os.Getenv("R31J_DECISION"))
	if err != nil {
		t.Fatal(err)
	}
	count := 0
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		count++
		var request struct {
			Subject decision.Subject `json:"subject"`
			Request decision.Request `json:"request"`
		}
		if err := json.NewDecoder(r.Body).Decode(&request); err != nil {
			t.Error(err)
		}
		if request.Subject.UserID != testOwner || request.Subject.WorkspaceID != testWorkspace || request.Request.CPU != 4000 {
			t.Errorf("fixture request does not match real Policy decision: %+v", request)
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write(raw)
	}))
	t.Cleanup(server.Close)
	return decision.StrictProvider{Inner: decision.HTTPProvider{BaseURL: server.URL}}, &count
}

func TestCoordinatorR31JHomeIdentityFromActualDecision(t *testing.T) {
	provider, _ := r31JProvider(t)
	verdict, err := provider.Decide(context.Background(), decision.Subject{UserID: testOwner, WorkspaceID: testWorkspace}, decision.Request{Pool: "cpu", CPU: 4000, Memory: 16 << 30})
	if err != nil || !verdict.Allow {
		t.Fatalf("cannot read real decision: %v %+v", err, verdict)
	}
	t.Run("wrong-uid-and-gid-rejected", func(t *testing.T) {
		spec := r31JSpec(false)
		securityOf(spec)["runAsUser"] = int64(31032)
		securityOf(spec)["runAsGroup"] = int64(31032)
		if got := rules(StaticViolations(parsePod(t, spec), verdict.Constraints)); !got[RuleNonRoot] {
			t.Errorf("real decision omitted identity enforcement: %v", got)
		}
	})
	t.Run("missing-home-must-be-rejected", func(t *testing.T) {
		spec := r31JSpec(false)
		spec["volumes"] = []any{}
		delete(containerOf(spec), "volumeMounts")
		if got := rules(StaticViolations(parsePod(t, spec), verdict.Constraints)); !got[RuleVolumeClaim] {
			t.Errorf("real decision did not require the personal Home: %v", got)
		}
	})
}

func TestCoordinatorR31JPublicVolumeFullReview(t *testing.T) {
	provider, calls := r31JProvider(t)
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		switch r.URL.Path {
		case "/api/v1/namespaces/" + testNamespace:
			_ = json.NewEncoder(w).Encode(map[string]any{"apiVersion": "v1", "kind": "Namespace",
				"metadata": map[string]any{"name": testNamespace, "labels": map[string]any{
					project.ManagedByLabel: project.ManagedByValue, project.OwnerIDLabel: testOwner,
				}, "annotations": map[string]any{project.HomeClaimAnno: r31JHomeName()}}})
		case "/api/v1/namespaces/" + testNamespace + "/persistentvolumeclaims/" + r31JHomeName():
			_ = json.NewEncoder(w).Encode(map[string]any{"apiVersion": "v1", "kind": "PersistentVolumeClaim",
				"metadata": map[string]any{"name": r31JHomeName(), "namespace": testNamespace,
					"uid": "synthetic-home-pvc", "labels": map[string]any{project.OwnerIDLabel: testOwner}},
				"spec": map[string]any{"storageClassName": "lab-home-longhorn", "volumeName": "synthetic-volume",
					"accessModes": []any{"ReadWriteMany"}}, "status": map[string]any{"phase": "Bound"}})
		default:
			http.NotFound(w, r)
		}
	}))
	defer api.Close()
	client, err := kube.New(api.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	handler := &Handler{Client: client, Decisions: provider, Namespace: "lab-runtime-system", ServiceAccount: "lab-runtime",
		ProvisionerNamespace: "lab-coder-pilot", ProvisionerServiceAccount: "coder"}
	obj := deploymentObject()
	obj["spec"].(map[string]any)["template"].(map[string]any)["spec"] = r31JSpec(true)
	response := handler.Review(context.Background(), requestFor("Deployment", obj, provisioner))
	if !response.Allowed {
		t.Errorf("server-approved public readonly mount rejected by full Handler.Review, policy_calls=%d, status=%+v", *calls, response.Status)
	}
	if *calls != 1 {
		t.Errorf("preliminary screen prevented the Policy decision: calls=%d", *calls)
	}
}
