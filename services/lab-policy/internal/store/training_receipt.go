package store

import (
	"net/netip"
	"strings"
	"unicode/utf8"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

// Select the credentials of one group member without ever accepting a
// caller-supplied host, swapping the two jobs, or mutating the old snapshot.
type trainingReceipt struct {
	job, pod  **uuid.UUID
	host      string
	confirmed *bool
	member    *model.TrainingMember
}

func registerReceipt(p *model.TrainingPlan, r model.TrainingReport) (*trainingReceipt, error) {
	conflict := model.NewError(model.CodeConflict, "training execution identity changed")
	if r.Phase == "" || r.Phase != p.Phase || r.NodeRank < 0 || r.NodeRank > 1 {
		return nil, conflict
	}
	c := &trainingReceipt{job: &p.JobUID, pod: &p.PodUID}
	if p.Placement != nil {
		placement := *p.Placement
		p.Placement = &placement
		c.host, c.confirmed = placement.Node, &placement.Confirmed
	}
	if p.Pair == nil {
		if r.NodeRank != 0 || r.LeaderIP != "" || (p.Phase == "train" && p.Spec.Hosts() != 1) {
			return nil, conflict
		}
	} else {
		if p.Phase != "train" || p.Spec.Hosts() != 2 || p.Placement == nil || p.Placement.Peer == nil {
			return nil, conflict
		}
		group := *p.Pair
		p.Pair = &group
		c.member = &group.Members[r.NodeRank]
		if c.member.Status == "retired" && r.Event != "retired" {
			return nil, conflict
		}
		otherJob, otherPod := group.JobUID, group.PodUID
		if r.NodeRank == 1 {
			if r.LeaderIP != "" || (group.LeaderIP == "" && r.Event != "retired") {
				return nil, conflict
			}
			otherJob, otherPod = p.JobUID, p.PodUID
			c.job, c.pod = &group.JobUID, &group.PodUID
			peer := *p.Placement.Peer
			p.Placement.Peer = &peer
			c.host, c.confirmed = peer.Node, &peer.Confirmed
		} else if r.LeaderIP != "" {
			ip, err := netip.ParseAddr(r.LeaderIP)
			if err != nil || !ip.Is4() || !ip.IsPrivate() || r.Node == "" || r.PodUID == nil ||
				group.LeaderIP != "" && group.LeaderIP != r.LeaderIP {
				return nil, conflict
			}
			group.LeaderIP = r.LeaderIP
		}
		if r.JobUID != nil && (sameUUID(r.JobUID, otherJob) || sameUUID(r.JobUID, otherPod)) ||
			r.PodUID != nil && (sameUUID(r.PodUID, otherJob) || sameUUID(r.PodUID, otherPod) || sameUUID(r.PodUID, r.JobUID)) {
			return nil, conflict
		}
	}
	if *c.job != nil && !sameUUID(*c.job, r.JobUID) || *c.pod != nil && !sameUUID(*c.pod, r.PodUID) {
		return nil, conflict
	}
	if r.Node != "" {
		if r.PodUID == nil || c.host != r.Node || (r.Event != "running" && r.Event != "completed" && r.Event != "observed" && r.Event != "failed") {
			return nil, conflict
		}
		*c.confirmed = true
	}
	if c.confirmed != nil && !*c.confirmed && (r.Event == "running" || r.Event == "completed") {
		return nil, conflict
	}
	return c, nil
}

func (c *trainingReceipt) recordLog(p *model.TrainingPlan, tail string) {
	if tail == "" {
		return
	}
	if c.member == nil {
		p.LogTail = tail
		return
	}
	// The HTTP limit is measured in bytes. Never split a multi-byte rune.
	if len(tail) > 8000 {
		tail = tail[len(tail)-8000:]
		for len(tail) > 0 && !utf8.RuneStart(tail[0]) {
			tail = tail[1:]
		}
	}
	c.member.LogTail = tail
	var logs []string
	for i, host := range []string{p.Placement.Node, p.Placement.Peer.Node} {
		if text := p.Pair.Members[i].LogTail; text != "" {
			logs = append(logs, "["+host+"]\n"+text)
		}
	}
	p.LogTail = strings.Join(logs, "\n")
}

// A success or release is final only when every participant reported it.
// The earlier participant stays bound until foreground deletion is verified.
func (c *trainingReceipt) mark(p *model.TrainingPlan, status string) bool {
	if c.member == nil {
		return true
	}
	if c.member.Status != "completed" || status == "retired" {
		c.member.Status = status
	}
	for _, m := range p.Pair.Members {
		if m.Status != status && !(status == "running" && m.Status == "completed") {
			return false
		}
	}
	return true
}
