package training

import (
	"net/netip"
	"slices"

	"lab.internal/training-hardware"
)

// ForObject only chooses a contract to check. Actual acceptance always
// requires the full Job/Pod comparison, including scheduler and UID checks.
func ForObject(p Plan, raw obj) Plan {
	m := metadata(raw)
	if p.Pair != nil && (str(m, "name") == Name(p)+"-peer" || str(m, "generateName") == Name(p)+"-peer-") {
		return forRank(p, 1)
	}
	return p
}

func forRank(p Plan, rank int) Plan {
	if rank == 1 && p.Pair != nil {
		p.NodeRank = 1
		p.JobUID, p.PodUID = p.Pair.JobUID, p.Pair.PodUID
	}
	return p
}

func memberPlacement(p Plan) *hardware.TrainingPlacement {
	if p.NodeRank != 1 || p.Placement == nil || p.Placement.Peer == nil {
		return p.Placement
	}
	v := *p.Placement
	v.Node, v.ObservedAt, v.Confirmed = v.Peer.Node, v.Peer.ObservedAt, v.Peer.Confirmed
	return &v
}

func validTopology(p Plan) bool {
	if p.Phase != "train" || p.Spec.Hosts() == 1 {
		return p.Pair == nil && p.NodeRank == 0 && (p.Placement == nil || p.Placement.Peer == nil)
	}
	group, placement := p.Pair, p.Placement
	if p.Spec.Hosts() != 2 || p.NodeRank < 0 || p.NodeRank > 1 || group == nil || placement == nil || placement.Peer == nil ||
		placement.Peer.ObservedAt.IsZero() || (group.PodUID != "" && (!ValidID(group.PodUID) || group.JobUID == "")) ||
		(group.JobUID != "" && (!ValidID(group.JobUID) || group.LeaderIP == "")) ||
		p.NodeRank == 1 && (p.JobUID != group.JobUID || p.PodUID != group.PodUID || group.LeaderIP == "" && p.Status != "stopping") ||
		p.NodeRank == 0 && ((p.JobUID != "" && p.JobUID == group.JobUID) || (p.PodUID != "" && p.PodUID == group.PodUID)) {
		return false
	}
	if group.LeaderIP != "" {
		ip, err := netip.ParseAddr(group.LeaderIP)
		if err != nil || !ip.Is4() || !ip.IsPrivate() || !placement.Confirmed || p.NodeRank == 0 && p.PodUID == "" {
			return false
		}
	}
	return slices.ContainsFunc(placement.Pairs(), func(pair hardware.Pair) bool {
		return pair.Cards() == p.Spec.Cards() && pair.Nodes == [2]string{placement.Node, placement.Peer.Node} && pair.Driver == placement.Driver
	})
}
