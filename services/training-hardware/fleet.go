package hardware

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"strings"
)

// The approved hosts are distinct from instantaneous capacity. Missing or
// unhealthy devices are not available just because their host is listed.
//
//go:embed fleet.json
var fleet []byte

type computeNode struct {
	Name    string `json:"name"`
	Type    string `json:"gpu_type_id"`
	Cards   int    `json:"cards"`
	Storage bool   `json:"storage"`
}

var nodes = approvedNodes()

func approvedNodes() map[string]computeNode {
	var entries []computeNode
	if err := json.Unmarshal(fleet, &entries); err != nil {
		panic(err)
	}
	known := make(map[string]bool)
	for _, p := range catalog {
		known[p.GPUTypeID] = true
	}
	hosts := make(map[string]computeNode)
	for _, n := range entries {
		if !ValidNode(n.Name) || strings.HasPrefix(n.Name, "lab-control-") || !known[n.Type] || n.Cards < 1 ||
			hosts[n.Name].Name != "" {
			panic(fmt.Errorf("invalid compute node %q", n.Name))
		}
		hosts[n.Name] = n
	}
	if len(hosts) == 0 {
		panic("empty compute inventory")
	}
	return hosts
}

// ComputeNode reports whether the controller may pin a helper to this node.
func ComputeNode(name string) bool {
	_, ok := nodes[name]
	return ok
}
