package hardware

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"slices"
)

// A pair is an explicit result of the cross-host collective test. Being
// schedulable on a new GPU or host is insufficient to join a group.
type Pair struct {
	GPUTypeID    string    `json:"gpu_type_id"`
	Environment  string    `json:"environment"`
	ImageDigest  string    `json:"image_digest"`
	Driver       string    `json:"driver"`
	CardsPerNode int       `json:"cards_per_node"`
	Nodes        [2]string `json:"nodes"`
}

//go:embed pairs.json
var approvedPairs []byte
var pairs = mustLoadPairs(approvedPairs)

func mustLoadPairs(data []byte) []Pair {
	entries, err := decodePairs(data, catalog, nodes)
	if err != nil {
		panic(fmt.Errorf("training pairs: %w", err))
	}
	return entries
}

func decodePairs(data []byte, profiles []TrainingProfile, fleet map[string]computeNode) ([]Pair, error) {
	// Reject extra hosts instead of silently truncating the JSON array to two.
	var input []struct {
		Pair
		Hosts []string `json:"nodes"`
	}
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.DisallowUnknownFields()
	if err := dec.Decode(&input); err != nil {
		return nil, err
	}
	if input == nil || dec.Decode(new(any)) != io.EOF {
		return nil, fmt.Errorf("invalid pair list")
	}
	var out []Pair
	for _, row := range input {
		g := row.Pair
		if len(row.Hosts) != 2 || row.Hosts[0] >= row.Hosts[1] || !driverVersion.MatchString(g.Driver) ||
			g.CardsPerNode < 1 || g.CardsPerNode > MaxCards/2 {
			return nil, fmt.Errorf("invalid or unordered GPU pair")
		}
		copy(g.Nodes[:], row.Hosts)
		for _, host := range g.Nodes {
			n, ok := fleet[host]
			if !ok || n.Type != g.GPUTypeID || n.Cards < g.CardsPerNode {
				return nil, fmt.Errorf("mismatched GPU pair on %s", host)
			}
		}
		if !slices.ContainsFunc(profiles, g.matches) || slices.Contains(out, g) {
			return nil, fmt.Errorf("duplicate pair or missing GPU environment")
		}
		out = append(out, g)
	}
	return out, nil
}

func (g Pair) matches(p TrainingProfile) bool {
	return g.GPUTypeID == p.GPUTypeID && g.Environment == p.Environment &&
		g.ImageDigest == p.ImageDigest && g.CardsPerNode <= p.MaxCards
}

func (p TrainingProfile) Pairs() []Pair {
	var out []Pair
	for _, g := range pairs {
		if g.matches(p) {
			out = append(out, g)
		}
	}
	return out
}

func (g Pair) Cards() int { return len(g.Nodes) * g.CardsPerNode }

func (p TrainingProfile) Supports(nodes, cards int) bool {
	switch nodes {
	case 1:
		return cards >= 1 && cards <= p.MaxCards
	case 2:
		return slices.ContainsFunc(pairs, func(g Pair) bool { return g.matches(p) && g.Cards() == cards })
	}
	return false
}

func (r Request) Hosts() int {
	if r.NodeCount == 0 {
		return 1
	}
	return r.NodeCount
}

// CPU, RAM and GPUs in an API request are totals. Each process group
// receives the same integral budget, never a rounded-up duplicate.
func (r Request) ValidBudget(cpu, memory int) bool {
	hosts := r.Hosts()
	return (hosts == 1 || hosts == 2) && cpu >= hosts && cpu <= 8 && cpu%hosts == 0 &&
		memory >= 2*hosts && memory <= 32 && memory%hosts == 0
}

func (r Request) ValidLinearExample(script string, cpu, memory int) bool {
	if r.GPUCount == nil || cpu != r.Hosts() || memory != 2*r.Hosts() {
		return false
	}
	if r.Hosts() == 2 {
		return r.Cards() >= 2 && script == "train_ddp.py" && r.Launcher == "torchrun"
	}
	return r.Hosts() == 1 && ((r.Cards() == 1 && script == "train.py" && r.Launcher == "python") ||
		(r.Cards() == 2 && script == "train_ddp.py" && r.Launcher == "torchrun"))
}
