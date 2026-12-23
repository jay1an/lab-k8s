package project

import (
	"math"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
)

func state() *desired.State {
	return &desired.State{
		Version:                1,
		Provisioner:            desired.Provisioner{Namespace: "lab-coder-pilot", ServiceAccount: "coder"},
		Coder:                  desired.Coder{Namespace: "lab-coder-pilot", ServicePort: 18443},
		WorkspacePublicGateway: "192.168.1.205",
		Users: []desired.User{{
			UserID:   "585608ca-cffb-4ccd-a426-cec3c4d5dd6e",
			Username: "alice",
			Status:   desired.StatusActive,
			Tier:     desired.TierGPU,
			Quota: desired.Quota{
				CPUMillicores: 24000,
				MemoryBytes:   103079215104,
				GPUTotal:      2,
				GPUStandard:   2,
				Pods:          4,
			},
			Home: desired.Home{Claim: "home-alice", Ready: true},
		}},
	}
}

func TestUserObjectsAreCompleteAndOrdered(t *testing.T) {
	st := state()
	objects := UserObjects(st, st.Users[0])
	kinds := make([]string, 0, len(objects))
	for _, obj := range objects {
		kinds = append(kinds, obj.Body["kind"].(string))
	}
	want := []string{"Namespace", "ResourceQuota", "LimitRange", "RoleBinding", "NetworkPolicy", "NetworkPolicy"}
	if len(kinds) != len(want) {
		t.Fatalf("kinds = %v", kinds)
	}
	for i := range want {
		if kinds[i] != want[i] {
			t.Fatalf("kinds = %v, want %v", kinds, want)
		}
	}
	if objects[0].Body["metadata"].(map[string]any)["name"] != "coder-u-"+st.Users[0].UserID {
		t.Fatal("the namespace must be derived from the immutable user id")
	}
}

func TestNamespaceCarriesManagedOwnerAndRestrictedPolicy(t *testing.T) {
	st := state()
	ns := UserObjects(st, st.Users[0])[0]
	labels := ns.Body["metadata"].(map[string]any)["labels"].(map[string]any)
	for key, want := range map[string]string{
		ManagedByLabel:                       ManagedByValue,
		OwnerIDLabel:                         st.Users[0].UserID,
		OwnerTierLabel:                       desired.TierGPU,
		"pod-security.kubernetes.io/enforce": "restricted",
	} {
		if got := labels[key]; got != want {
			t.Errorf("label %s = %v, want %s", key, got, want)
		}
	}
	if ns.Body["metadata"].(map[string]any)["annotations"].(map[string]any)[HomeClaimAnno] != "home-alice" {
		t.Error("the trusted home claim must be recorded on the namespace")
	}
}

func TestQuotaProjectsBudget(t *testing.T) {
	st := state()
	quota := UserObjects(st, st.Users[0])[1]
	hard := quota.Body["spec"].(map[string]any)["hard"].(map[string]any)
	want := map[string]string{
		"requests.cpu":            "24000m",
		"limits.cpu":              "24000m",
		"requests.memory":         "103079215104",
		"limits.memory":           "103079215104",
		"requests.nvidia.com/gpu": "2",
		"limits.nvidia.com/gpu":   "2",
		"pods":                    "4",
	}
	for key, value := range want {
		if got := hard[key]; got != value {
			t.Errorf("%s = %v, want %s", key, got, value)
		}
	}
}

func TestSuspendedUserScalesQuotaToZero(t *testing.T) {
	st := state()
	user := st.Users[0]
	user.Status = desired.StatusSuspended
	quota := UserObjects(st, user)[1]
	hard := quota.Body["spec"].(map[string]any)["hard"].(map[string]any)
	for _, key := range []string{"pods", "requests.cpu", "requests.memory", "limits.cpu", "limits.memory", "requests.nvidia.com/gpu"} {
		if hard[key] != "0" {
			t.Errorf("%s = %v, want 0", key, hard[key])
		}
	}
}

func TestRoleBindingScopesProvisionerToTheNamespace(t *testing.T) {
	st := state()
	binding := UserObjects(st, st.Users[0])[3]
	if binding.Namespace != "coder-u-"+st.Users[0].UserID {
		t.Fatalf("binding namespace = %s", binding.Namespace)
	}
	subjects := binding.Body["subjects"].([]any)
	subject := subjects[0].(map[string]any)
	if subject["name"] != "coder" || subject["namespace"] != "lab-coder-pilot" {
		t.Fatalf("subject = %+v", subject)
	}
	if binding.Body["roleRef"].(map[string]any)["kind"] != "ClusterRole" {
		t.Fatal("the provisioner must be bound through a ClusterRole")
	}
}

func TestNetworkPolicyKeepsCoderAndDNSButDeniesTheRest(t *testing.T) {
	st := state()
	policies := UserObjects(st, st.Users[0])
	allow := policies[5].Body["spec"].(map[string]any)
	egress := allow["egress"].([]any)
	if len(egress) != 4 {
		t.Fatalf("egress rules = %d, want same-namespace, DNS, coder and the public gateway", len(egress))
	}
	dns := egress[1].(map[string]any)["to"].([]any)[0].(map[string]any)["namespaceSelector"].(map[string]any)["matchLabels"].(map[string]any)
	if dns["kubernetes.io/metadata.name"] != "kube-system" {
		t.Fatalf("dns selector = %+v", dns)
	}
	gateway := egress[3].(map[string]any)
	gatewayTo := gateway["to"].([]any)[0].(map[string]any)["ipBlock"].(map[string]any)["cidr"]
	gatewayPort := gateway["ports"].([]any)[0].(map[string]any)["port"]
	if gatewayTo != "192.168.1.205/32" || gatewayPort != 443 {
		t.Fatalf("public gateway egress = %v:%v, want 192.168.1.205/32:443", gatewayTo, gatewayPort)
	}
	coder := egress[2].(map[string]any)
	ports := coder["ports"].([]any)
	if ports[0].(map[string]any)["port"] != 18443 {
		t.Fatalf("coder port = %+v", ports)
	}
	deny := policies[4].Body["spec"].(map[string]any)
	if deny["podSelector"].(map[string]any) == nil || len(deny["podSelector"].(map[string]any)) != 0 {
		t.Fatal("default deny must select every pod in the namespace")
	}
}

func TestParseQuantities(t *testing.T) {
	cpu := map[string]int64{"500m": 500, "4": 4000, "0.5": 500, "1.25": 1250, "2": 2000}
	for in, want := range cpu {
		got, err := ParseMilliCPU(in)
		if err != nil || got != want {
			t.Errorf("ParseMilliCPU(%q) = %d, %v; want %d", in, got, err, want)
		}
	}
	memory := map[string]int64{"1Gi": 1 << 30, "16Gi": 16 << 30, "512Mi": 512 << 20, "1000": 1000}
	for in, want := range memory {
		got, err := ParseMemoryBytes(in)
		if err != nil || got != want {
			t.Errorf("ParseMemoryBytes(%q) = %d, %v; want %d", in, got, err, want)
		}
	}
	if _, err := ParseMemoryBytes("nope"); err == nil {
		t.Error("expected an error for an invalid quantity")
	}
	if got, _ := ParseMemoryBytes("1.5Gi"); got != int64(1.5*float64(int64(1)<<30)) && got != int64(math.Round(1.5*float64(int64(1)<<30))) {
		t.Errorf("fractional Gi = %d", got)
	}
}

func TestQuotaProjectsHomeStorageFromBudget(t *testing.T) {
	st := state()
	user := st.Users[0]
	user.Quota.HomeStorageBytes = 100 << 30
	hard := UserObjects(st, user)[1].Body["spec"].(map[string]any)["hard"].(map[string]any)
	if hard["persistentvolumeclaims"] != "1" {
		t.Fatalf("persistentvolumeclaims = %v, want 1", hard["persistentvolumeclaims"])
	}
	if hard["requests.storage"] != "107374182400" {
		t.Fatalf("requests.storage = %v, want the budgeted bytes", hard["requests.storage"])
	}

	user.Quota.HomeStorageBytes = 0
	hard = UserObjects(st, user)[1].Body["spec"].(map[string]any)["hard"].(map[string]any)
	if hard["persistentvolumeclaims"] != "0" || hard["requests.storage"] != "0" {
		t.Fatalf("a zero budget must project explicit zeros, got %v / %v",
			hard["persistentvolumeclaims"], hard["requests.storage"])
	}
}

func TestWorkspaceGatewayMustBeOneControlledIPv4(t *testing.T) {
	for _, gateway := range []string{"", "10.0.0.179/24", "192.168.1.0/24", "not-an-ip", "2001:db8::1"} {
		st := state()
		st.WorkspacePublicGateway = gateway
		for _, object := range UserObjects(st, st.Users[0]) {
			if object.Name != "lab-runtime-workspace" || object.Body["kind"] != "NetworkPolicy" {
				continue
			}
			egress := object.Body["spec"].(map[string]any)["egress"].([]any)
			for _, rule := range egress {
				to := rule.(map[string]any)["to"].([]any)
				for _, peer := range to {
					if block, ok := peer.(map[string]any)["ipBlock"].(map[string]any); ok {
						t.Fatalf("gateway %q emitted an ipBlock %v", gateway, block)
					}
				}
			}
		}
	}
}

func TestTrainingQuotaDoesNotAddCompute(t *testing.T) {
	u := state().Users[0]
	hard := func() map[string]any { return quotaObject(u).Body["spec"].(map[string]any)["hard"].(map[string]any) }
	prior := hard()
	u.Quota.Training = true
	active := hard()
	for _, k := range []string{"requests.cpu", "limits.cpu", "requests.memory", "limits.memory", "requests.nvidia.com/gpu", "limits.nvidia.com/gpu", "persistentvolumeclaims", "requests.storage"} {
		if active[k] != prior[k] {
			t.Fatal("changed quota", k)
		}
	}
	if active["pods"] != "5" || prior["pods"] != "4" {
		t.Fatal("expected one task Pod")
	}
	u.Status = "suspended"
	if hard()["pods"] != "0" {
		t.Fatal("disabled account")
	}
}
