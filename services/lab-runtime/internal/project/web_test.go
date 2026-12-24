package project

import (
	"net/netip"
	"reflect"
	"testing"

	"lab.example.org/lab-runtime/internal/desired"
)

func TestPublicWebOnlyActiveInteractive(t *testing.T) {
	user := state().Users[0]
	for _, tc := range []struct {
		status        string
		enabled, want bool
	}{
		{desired.StatusActive, true, true}, {desired.StatusActive, false, false},
		{desired.StatusSuspended, true, false}, {"", true, false},
	} {
		user.Status = tc.status
		policy := PublicWeb(user, tc.enabled)
		spec := policy.Body["spec"].(map[string]any)
		selector := map[string]any{
			"matchLabels":      map[string]any{"app": "coder-workspace", ManagedByLabel: ManagedByValue, OwnerIDLabel: user.UserID},
			"matchExpressions": []any{map[string]any{"key": WorkspaceIDLabel, "operator": "Exists"}},
		}
		if policy.Name != "lab-runtime-public-web" || policy.Namespace != desired.Namespace(user.UserID) ||
			!reflect.DeepEqual(spec["podSelector"], selector) || !reflect.DeepEqual(spec["policyTypes"], []any{"Egress"}) || len(spec) != 3 {
			t.Fatal("unexpected policy scope")
		}
		rules := spec["egress"].([]any)
		if !tc.want {
			if len(rules) != 0 {
				t.Fatalf("unexpected access %+v", tc)
			}
			continue
		}
		ports := []any{map[string]any{"protocol": "TCP", "port": 80}, map[string]any{"protocol": "TCP", "port": 443}}
		if len(rules) != 1 {
			t.Fatal("expected one egress rule")
		}
		rule := rules[0].(map[string]any)
		dst := rule["to"].([]any)
		if !reflect.DeepEqual(rule["ports"], ports) || len(dst) != 1 {
			t.Fatal("unexpected egress")
		}
		ip := dst[0].(map[string]any)["ipBlock"].(map[string]any)
		if ip["cidr"] != "0.0.0.0/0" {
			t.Fatal("IPv4 only")
		}
		blocked := func(addr string) bool {
			for _, block := range ip["except"].([]string) {
				if netip.MustParsePrefix(block).Contains(netip.MustParseAddr(addr)) {
					return true
				}
			}
			return false
		}
		for _, addr := range []string{"0.0.0.0", "10.0.1.2", "47.108.198.164", "100.64.0.1", "100.127.255.254",
			"127.0.0.1", "169.254.169.254", "172.20.12.1", "172.21.145.177", "172.31.255.254", "192.168.1.201",
			"192.168.1.206", "192.0.2.1", "198.18.1.2", "203.0.113.2", "224.0.0.1", "255.255.255.255"} {
			if !blocked(addr) {
				t.Errorf("missing exception %s", addr)
			}
		}
		if blocked("140.82.112.4") || blocked("151.101.0.223") {
			t.Fatal("public address excluded")
		}
	}
}
