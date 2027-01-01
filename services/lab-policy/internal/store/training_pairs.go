package store

import (
	"slices"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/training-hardware"
)

// One choice per certified shape. An empty slots list means that the shape
// is supported but no whole group currently fits. Hosts are never supplied
// by a user. A stale or incompatible driver removes the group entirely.
type TrainingPairOption struct {
	Cards int            `json:"cards"`
	Slots []TrainingSlot `json:"slots"`
}

type hostPair struct {
	group         hardware.Pair
	first, second trainingNode
}

func (c trainingCapacity) hostPairs() []hostPair {
	byName := make(map[string]trainingNode, len(c.nodes))
	for _, n := range c.nodes {
		if _, duplicate := byName[n.Name]; duplicate {
			return nil
		}
		byName[n.Name] = n
	}
	var out []hostPair
	for _, g := range c.TrainingProfile.Pairs() {
		a, b := byName[g.Nodes[0]], byName[g.Nodes[1]]
		if a.Driver != g.Driver || b.Driver != g.Driver || a.DriverCUDA != b.DriverCUDA ||
			a.Total < g.CardsPerNode || b.Total < g.CardsPerNode {
			continue
		}
		out = append(out, hostPair{g, a, b})
	}
	return out
}

func (p hostPair) slot(available int) TrainingSlot {
	a, b := p.first.slot(p.group.CardsPerNode), p.second.slot(p.group.CardsPerNode)
	if min(a.Cards, b.Cards) < p.group.CardsPerNode || available < p.group.Cards() {
		return TrainingSlot{}
	}
	return TrainingSlot{Cards: p.group.Cards(), CPU: min(8, 2*a.CPU, 2*b.CPU), MemoryGiB: min(32, 2*a.MemoryGiB, 2*b.MemoryGiB)}
}

func (c trainingCapacity) pairOptions() []TrainingPairOption {
	if c.Available == nil {
		return nil
	}
	var out []TrainingPairOption
	for _, pair := range c.hostPairs() {
		cards := pair.group.Cards()
		i := slices.IndexFunc(out, func(o TrainingPairOption) bool { return o.Cards == cards })
		if i < 0 {
			i = len(out)
			out = append(out, TrainingPairOption{Cards: cards, Slots: []TrainingSlot{}})
		}
		slot := pair.slot(*c.Available)
		if slot.Cards != 0 && !slices.Contains(out[i].Slots, slot) {
			out[i].Slots = append(out[i].Slots, slot)
		}
	}
	return out
}

func (c trainingCapacity) placePair(s model.TrainingSpec) (*model.TrainingPlacement, string) {
	reason := "waiting_for_inventory"
	for _, pair := range c.hostPairs() {
		if pair.group.Cards() != s.Cards() {
			continue
		}
		slot := pair.slot(*c.Available)
		if slot.Cards == 0 {
			if reason == "waiting_for_inventory" {
				reason = "waiting_for_pair"
			}
			continue
		}
		if slot.CPU < s.CPU || slot.MemoryGiB < s.MemoryGiB {
			reason = "waiting_for_pair"
			continue
		}
		a, b := pair.first, pair.second
		return &model.TrainingPlacement{TrainingProfile: c.TrainingProfile, Node: a.Name, Driver: a.Driver, DriverCUDA: a.DriverCUDA, ObservedAt: a.ObservedAt,
			Peer: &hardware.TrainingPeer{Node: b.Name, ObservedAt: b.ObservedAt}}, ""
	}
	return nil, reason
}
