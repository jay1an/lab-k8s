package hardware

import (
	"encoding/json"
	"testing"
)

func TestPairsBoundToHardwareImageAndOrderedHosts(t *testing.T) {
	// A future model is a catalogue entry, not a special execution mode.
	p := catalog[0]
	p.GPUTypeID = "future-board-40gb"
	p.MaxCards = 4
	p.GPUTier = "premium"
	a, b := "compute-a", "compute-b"
	fleet := map[string]computeNode{
		a: {Name: a, Type: p.GPUTypeID, Cards: 4},
		b: {Name: b, Type: p.GPUTypeID, Cards: 4},
	}
	group := Pair{GPUTypeID: p.GPUTypeID, Environment: p.Environment, ImageDigest: p.ImageDigest, Driver: "600.1.2", CardsPerNode: 4, Nodes: [2]string{a, b}}
	encode := func(v any) []byte {
		t.Helper()
		buf, err := json.Marshal(v)
		if err != nil {
			t.Fatal(err)
		}
		return buf
	}
	valid := encode([]Pair{group})
	verify := func(data []byte) ([]Pair, error) { return decodePairs(data, []TrainingProfile{p}, fleet) }
	got, err := verify(valid)
	if err != nil || len(got) != 1 || got[0] != group || got[0].Cards() != 8 || len(p.Pairs()) != 0 {
		t.Fatal(got, err)
	}
	tests := map[string]func(*Pair){
		"uncertified model": func(g *Pair) { g.GPUTypeID = "unverified" },
		"other image":       func(g *Pair) { g.ImageDigest = "sha256:other" },
		"other environment": func(g *Pair) { g.Environment = "different" },
		"unknown driver":    func(g *Pair) { g.Driver = "newest" },
		"too many cards":    func(g *Pair) { g.CardsPerNode = 5 },
		"duplicate host":    func(g *Pair) { g.Nodes[1] = a },
		"unknown host":      func(g *Pair) { g.Nodes[1] = "compute-c" },
		"unstable order":    func(g *Pair) { g.Nodes = [2]string{b, a} },
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			changed := group
			mutate(&changed)
			if _, err := verify(encode([]Pair{changed})); err == nil {
				t.Fatal("unexpectedly certified")
			}
		})
	}
	var extra []map[string]any
	if err := json.Unmarshal(valid, &extra); err != nil {
		t.Fatal(err)
	}
	extra[0]["nodes"] = []string{a, b, "third"}
	for _, data := range [][]byte{encode(extra), encode([]Pair{group, group}), []byte("null"), append(valid, valid...)} {
		if _, err := verify(data); err == nil {
			t.Fatal("invalid pair list")
		}
	}
	fleet[b] = computeNode{Name: b, Type: "another-board", Cards: 4}
	if _, err := verify(valid); err == nil {
		t.Fatal("mixed GPU group")
	}
}

func TestDistributedSelectionRequiresDeclaredTopology(t *testing.T) {
	group := pairs[0]
	count := group.Cards()
	req := Request{GPUCount: &count, NodeCount: 2, Launcher: "torchrun", GPUTypeID: group.GPUTypeID, Environment: group.Environment}
	if len(req.Candidates()) == 0 || !req.ValidBudget(2, 4) || !req.ValidBudget(8, 32) || req.ValidBudget(3, 4) || req.ValidBudget(4, 7) || req.ValidBudget(2, 2) {
		t.Fatal("distributed limits")
	}
	req.Launcher = "python"
	if len(req.Candidates()) != 0 {
		t.Fatal("distributed python")
	}
	req.Launcher = "torchrun"
	req.NodeCount = 3
	if len(req.Candidates()) != 0 {
		t.Fatal("unsupported group size")
	}
	req.NodeCount = 2
	count--
	if len(req.Candidates()) != 0 {
		t.Fatal("odd distributed card count")
	}
}
