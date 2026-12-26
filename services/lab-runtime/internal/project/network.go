package project

import (
	_ "embed"
	"encoding/json"
	"net"
	"strings"

	"lab.example.org/lab-runtime/internal/desired"
)

func networkPolicies(state *desired.State, user desired.User) []Object {
	namespace := desired.Namespace(user.UserID)
	gateway := ""
	if ip := net.ParseIP(strings.TrimSpace(state.WorkspacePublicGateway)); ip != nil && ip.To4() != nil {
		gateway = ip.String()
	}
	labels := map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue}
	deny := Object{
		Resource:  NetworkPolicyRes,
		Namespace: namespace,
		Name:      "lab-runtime-default-deny",
		Body: map[string]any{
			"apiVersion": "networking.k8s.io/v1",
			"kind":       "NetworkPolicy",
			"metadata": map[string]any{
				"name":      "lab-runtime-default-deny",
				"namespace": namespace,
				"labels":    labels,
			},
			"spec": map[string]any{
				"podSelector": map[string]any{},
				"policyTypes": []any{"Ingress", "Egress"},
			},
		},
	}

	workspaceSelector := map[string]any{"matchLabels": map[string]any{"app": "coder-workspace"}}
	coderNamespace := state.Coder.Namespace
	coderSelector := map[string]any{"matchLabels": map[string]any{"app": "coder"}}
	if state.Coder.ServiceLabel != "" {
		coderSelector = map[string]any{"matchLabels": map[string]any{"app": state.Coder.ServiceLabel}}
	}
	port := state.Coder.ServicePort

	allowed := Object{
		Resource:  NetworkPolicyRes,
		Namespace: namespace,
		Name:      "lab-runtime-workspace",
		Body: map[string]any{
			"apiVersion": "networking.k8s.io/v1",
			"kind":       "NetworkPolicy",
			"metadata": map[string]any{
				"name":      "lab-runtime-workspace",
				"namespace": namespace,
				"labels":    labels,
			},
			"spec": map[string]any{
				"podSelector": workspaceSelector,
				"policyTypes": []any{"Ingress", "Egress"},
				"ingress": []any{
					map[string]any{
						"from":  []any{map[string]any{"podSelector": map[string]any{"matchLabels": map[string]any{"app": "coder-workspace"}}}},
						"ports": []any{map[string]any{"protocol": "TCP"}},
					},
					map[string]any{
						"from": []any{map[string]any{
							"namespaceSelector": map[string]any{"matchLabels": map[string]any{"kubernetes.io/metadata.name": coderNamespace}},
							"podSelector":       coderSelector,
						}},
						"ports": []any{map[string]any{"protocol": "TCP"}},
					},
				},
				"egress": []any{
					map[string]any{
						"to":    []any{map[string]any{"podSelector": map[string]any{"matchLabels": map[string]any{"app": "coder-workspace"}}}},
						"ports": []any{map[string]any{"protocol": "TCP"}},
					},
					map[string]any{
						"to": []any{map[string]any{
							"namespaceSelector": map[string]any{"matchLabels": map[string]any{"kubernetes.io/metadata.name": "kube-system"}},
							"podSelector":       map[string]any{"matchLabels": map[string]any{"k8s-app": "kube-dns"}},
						}},
						"ports": []any{
							map[string]any{"protocol": "UDP", "port": 53},
							map[string]any{"protocol": "TCP", "port": 53},
						},
					},
					map[string]any{
						"to": []any{map[string]any{
							"namespaceSelector": map[string]any{"matchLabels": map[string]any{"kubernetes.io/metadata.name": coderNamespace}},
							"podSelector":       coderSelector,
						}},
						"ports": []any{map[string]any{"protocol": "TCP", "port": port}},
					},
				},
			},
		},
	}
	if gateway != "" {
		rule := map[string]any{"to": []any{map[string]any{"ipBlock": map[string]any{
			"cidr": gateway + "/32"}}}, "ports": []any{map[string]any{"protocol": "TCP", "port": 443}}}
		allowed.Body["spec"].(map[string]any)["egress"] = append(
			allowed.Body["spec"].(map[string]any)["egress"].([]any), rule)
	}
	rules := []Object{deny, allowed}
	if user.ManagedStudent {
		rules = append(rules, studentPackages(user))
	}
	return rules
}

// New students use the same internal Python index as the initial cohort.
// Keep this separate from DNS/Coder rules: the selector must match a real
// workspace for this owner, never an initialization or training Pod.
func studentPackages(user desired.User) Object {
	const name = "lab-runtime-python-index"
	egress := []any{}
	if user.Status == desired.StatusActive {
		egress = append(egress, map[string]any{
			"to": []any{map[string]any{
				"namespaceSelector": map[string]any{"matchLabels": map[string]any{"kubernetes.io/metadata.name": "lab-python-index"}},
				"podSelector":       map[string]any{"matchLabels": map[string]any{"app": "lab-python-index"}},
			}},
			"ports": []any{map[string]any{"protocol": "TCP", "port": 8443}},
		})
	}
	return workspaceEgress(user, name, egress)
}

// Exclude special IPv4 networks, including Pod/Service ranges, and the
// lab's public VPN control host. The QA trial uses the same list.
//
//go:embed web_exceptions.json
var webExceptionsJSON []byte

var webExceptions = func() []string {
	var ranges []string
	if err := json.Unmarshal(webExceptionsJSON, &ranges); err != nil || len(ranges) == 0 {
		panic("invalid embedded web exceptions")
	}
	return ranges
}()

// PublicWeb owns a separate policy so disabling outbound web never removes
// DNS, Coder, package access or existing training policy. Always reconcile
// an empty grant on suspension or shutdown to withdraw a previous grant.
func PublicWeb(user desired.User, enabled bool) Object {
	egress := []any{}
	if enabled && user.Status == desired.StatusActive {
		egress = append(egress, map[string]any{
			"to": []any{map[string]any{"ipBlock": map[string]any{
				"cidr": "0.0.0.0/0", "except": webExceptions,
			}}},
			"ports": []any{
				map[string]any{"protocol": "TCP", "port": 80},
				map[string]any{"protocol": "TCP", "port": 443},
			},
		})
	}
	return workspaceEgress(user, "lab-runtime-public-web", egress)
}

func workspaceEgress(user desired.User, name string, egress []any) Object {
	ns := desired.Namespace(user.UserID)
	return Object{
		Resource: NetworkPolicyRes, Namespace: ns, Name: name,
		Body: map[string]any{
			"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy",
			"metadata": map[string]any{"name": name, "namespace": ns,
				"labels": map[string]any{PartOfLabel: PartOfValue, ManagedByLabel: ManagedByValue, OwnerIDLabel: user.UserID}},
			"spec": map[string]any{
				"policyTypes": []any{"Egress"}, "egress": egress,
				"podSelector": map[string]any{
					"matchLabels":      map[string]any{"app": "coder-workspace", ManagedByLabel: ManagedByValue, OwnerIDLabel: user.UserID},
					"matchExpressions": []any{map[string]any{"key": "lab.example/workspace-id", "operator": "Exists"}},
				},
			},
		},
	}
}
