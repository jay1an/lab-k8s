package project

import "testing"

// W5 R15N: the workspace egress allowlist is exactly the same-namespace peers,
// DNS, the Coder service and the single public gateway address on 443. Any
// other destination, including an arbitrary external address, has no rule and
// is therefore denied by the default-deny policy.
func TestW5WorkspaceEgressAllowlistIsExact(t *testing.T) {
	st := state()
	policies := UserObjects(st, st.Users[0])
	var egress []any
	var denyBody map[string]any
	for _, p := range policies {
		spec, _ := p.Body["spec"].(map[string]any)
		if spec == nil {
			continue
		}
		if e, ok := spec["egress"].([]any); ok && len(e) > 0 {
			egress = e
		}
		if sel, ok := spec["podSelector"].(map[string]any); ok && len(sel) == 0 {
			denyBody = spec
		}
	}
	if denyBody == nil {
		t.Fatal("no default-deny policy selects every pod")
	}
	types, _ := denyBody["policyTypes"].([]any)
	seen := map[string]bool{}
	for _, v := range types {
		seen[v.(string)] = true
	}
	if !seen["Ingress"] || !seen["Egress"] {
		t.Fatalf("default deny policyTypes = %v", types)
	}
	if len(egress) != 4 {
		t.Fatalf("egress rules = %d, want 4", len(egress))
	}
	var cidrs []string
	gatewayPorts := -1
	for _, rule := range egress {
		r := rule.(map[string]any)
		for _, to := range r["to"].([]any) {
			m := to.(map[string]any)
			ib, ok := m["ipBlock"].(map[string]any)
			if !ok {
				continue
			}
			cidrs = append(cidrs, ib["cidr"].(string))
			ports, _ := r["ports"].([]any)
			gatewayPorts = len(ports)
			if len(ports) != 1 {
				t.Fatalf("gateway rule ports = %v", ports)
			}
			p := ports[0].(map[string]any)
			if p["protocol"] != "TCP" || p["port"] != 443 {
				t.Fatalf("gateway rule port = %v", p)
			}
		}
	}
	wantGateway := st.WorkspacePublicGateway + "/32"
	if len(cidrs) != 1 || cidrs[0] != wantGateway {
		t.Fatalf("ipBlock destinations = %v, want only %s", cidrs, wantGateway)
	}
	if gatewayPorts != 1 {
		t.Fatal("gateway rule missing")
	}
	// DNS must still be reachable, otherwise the name lookup for anything not
	// covered by hostAliases fails before policy even matters.
	dns := false
	for _, rule := range egress {
		r := rule.(map[string]any)
		for _, to := range r["to"].([]any) {
			m := to.(map[string]any)
			ns, ok := m["namespaceSelector"].(map[string]any)
			if !ok {
				continue
			}
			if ns["matchLabels"].(map[string]any)["kubernetes.io/metadata.name"] == "kube-system" {
				dns = true
			}
		}
	}
	if !dns {
		t.Fatal("DNS egress rule missing")
	}
}
