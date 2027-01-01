package training

import (
	"context"
	"fmt"
	"log/slog"
	"regexp"
	"slices"
	"strings"
	"time"
	"unicode"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

type API interface {
	PollTraining(context.Context) ([]Plan, error)
	ReportTraining(context.Context, string, Report) (Plan, error)
	TrainingPlan(context.Context, string) (Plan, error)
}

type Controller struct {
	API             API
	Kube            *kube.Client
	Owners          []string
	PilotOwners     []string
	ManagedStudents bool
	Logger          *slog.Logger
}

func (c *Controller) Run(ctx context.Context) {
	tick := time.NewTicker(2 * time.Second)
	defer tick.Stop()
	for {
		if ctx.Err() != nil {
			return
		}
		if err := c.Scan(ctx); err != nil && ctx.Err() == nil {
			c.Logger.Warn("training reconciliation incomplete", "error", err.Error())
		}
		select {
		case <-ctx.Done():
			return
		case <-tick.C:
		}
	}
}

func (c *Controller) Scan(ctx context.Context) error {
	plans, err := c.API.PollTraining(ctx)
	if err != nil {
		return fmt.Errorf("training plan fetch failed")
	}
	// Only fetch a second, independent policy snapshot for managed students.
	// A new UUID in a job is not by itself authority to run in its namespace.
	dynamic := map[string]bool{}
	for _, p := range plans {
		if slices.Contains(c.Owners, p.Owner) {
			continue
		}
		if !c.ManagedStudents {
			break
		}
		reader, ok := c.API.(interface {
			DesiredState(context.Context, int64) (policy.DesiredState, error)
		})
		if !ok {
			break
		}
		state, e := reader.DesiredState(ctx, 0)
		if e != nil || state.Validate() != nil {
			break
		}
		for _, u := range state.Users {
			if u.ManagedStudent || slices.Contains(c.PilotOwners, u.UserID) {
				// Access can be revoked before the last Pod exits. Keep
				// namespace ownership and permission to start separate.
				dynamic[u.UserID] = u.ManagedTraining
			}
		}
		break
	}
	var failure error
	for _, p := range plans {
		canRun, managed := dynamic[p.Owner]
		if (!slices.Contains(c.Owners, p.Owner) && (!managed || (!canRun && p.Status != "stopping"))) || !Valid(p) {
			failure = fmt.Errorf("training plan not in managed scope")
			continue
		}
		if p.Pair == nil {
			if err := c.step(ctx, p, 0); err != nil {
				failure = fmt.Errorf("job %s phase %s: %w", p.ID, p.Phase, err)
			}
			continue
		}
		for rank, m := range p.Pair.Members {
			if m.Status == "retired" || (rank == 1 && p.Pair.LeaderIP == "" && p.Status != "stopping") {
				continue
			}
			if err := c.step(ctx, p, rank); err != nil {
				failure = fmt.Errorf("job %s host %d: %w", p.ID, rank, err)
			}
		}
	}
	return failure
}

func (c *Controller) report(ctx context.Context, p Plan, r Report) (Plan, error) {
	r.Phase = p.Phase
	r.NodeRank = p.NodeRank
	if r.JobUID == "" {
		r.JobUID = p.JobUID
	}
	if r.PodUID == "" {
		r.PodUID = p.PodUID
	}
	got, err := c.API.ReportTraining(ctx, p.ID, r)
	if err != nil || got.Owner != p.Owner || got.ID != p.ID {
		return Plan{}, fmt.Errorf("training report not confirmed")
	}
	return forRank(got, p.NodeRank), nil
}
func (c *Controller) fail(ctx context.Context, p Plan, why string) error {
	_, err := c.report(ctx, p, Report{Event: "failed", Reason: why})
	return err
}

// One snapshot of the complete owner namespace per active phase. Inspect
// both owner references and labels. Do not release on an incomplete response.
func findChild(p Plan, pods []obj) (obj, error) {
	var child obj
	for _, pod := range pods {
		interested := ID(pod) == p.ID || p.PodUID != "" && UID(pod) == p.PodUID
		if p.Pair != nil && interested && UID(pod) != p.PodUID {
			sibling := p
			sibling.NodeRank = 1 - p.NodeRank
			if str(metadata(pod), "generateName") == Name(sibling)+"-" {
				interested = false
			}
		}
		refs, _ := metadata(pod)["ownerReferences"].([]any)
		for _, raw := range refs {
			ref, _ := raw.(obj)
			if ref["kind"] == "Job" && (ref["name"] == Name(p) || p.JobUID != "" && ref["uid"] == p.JobUID) {
				interested = true
			}
		}
		if !interested {
			continue
		}
		if child != nil {
			return nil, fmt.Errorf("ambiguous job children")
		}
		pod = FromList(pod, "pods")
		if err := MatchPod(p, pod, true); err != nil {
			return nil, err
		}
		child = pod
	}
	return child, nil
}

var ansi = regexp.MustCompile("\\x1b\\[[0-9;?]*[ -/]*[@-~]")

func (c *Controller) tail(ctx context.Context, p Plan, pod obj) string {
	name := str(metadata(pod), "name")
	raw, err := c.Kube.TrainingLog(ctx, Namespace(p), name)
	if err != nil || raw == "" {
		return ""
	}
	live, found, err := c.Kube.GetObject(ctx, project.PodResource, Namespace(p), name)
	if err != nil || !found || UID(live) != UID(pod) || MatchPod(p, live, true) != nil {
		return ""
	}
	return strings.Map(func(r rune) rune {
		if r == '\t' || r == '\n' {
			return r
		}
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return -1
		}
		return r
	}, ansi.ReplaceAllString(strings.ToValidUTF8(raw, ""), ""))
}

func (c *Controller) step(ctx context.Context, root Plan, rank int) error {
	p := forRank(root, rank)
	ns, name := Namespace(p), Name(p)
	job, found, err := c.Kube.GetObject(ctx, project.JobResource, ns, name)
	if err != nil {
		return fmt.Errorf("Job lookup failed")
	}
	if !found && p.Status != "stopping" && p.JobUID == "" {
		if !time.Now().Before(p.Deadline) {
			return c.fail(ctx, p, "deadline")
		}
		if err := CheckHome(ctx, c.Kube, p); err != nil {
			return err
		}
		request, err := Build(p, true)
		if err != nil {
			return err
		}
		job, err = c.Kube.CreateObject(ctx, project.JobResource, ns, request)
		if err != nil {
			return fmt.Errorf("suspended Job creation not confirmed")
		}
		found = true
	}
	if found {
		if err := MatchJob(p, job); err != nil {
			return err
		}
		if p.JobUID == "" {
			if !suspended(job) {
				return fmt.Errorf("unregistered active Job")
			}
			enrolled, err := c.report(ctx, p, Report{Event: "bound", JobUID: UID(job)})
			if err != nil {
				return err
			}
			if enrolled.JobUID != UID(job) || !Valid(enrolled) {
				return fmt.Errorf("unconfirmed Job identity")
			}
			p = enrolled
		}
	}
	pods, ok, err := c.Kube.ListObjectsPresent(ctx, project.PodResource, ns, "")
	if err != nil || !ok {
		return fmt.Errorf("incomplete Pod listing")
	}
	observed := time.Now()
	pod, err := findChild(p, pods)
	if err != nil {
		return err
	}
	if p.Status == "stopping" {
		if pod != nil && p.PodUID == "" {
			_, err := c.report(ctx, p, Report{Event: "observed", PodUID: UID(pod)})
			return err
		}
		if found {
			if metadata(job)["deletionTimestamp"] != nil {
				return nil
			}
			if err := c.Kube.DeleteOwnedObject(ctx, project.JobResource, ns, name, p.JobUID); err != nil {
				return fmt.Errorf("foreground retirement pending")
			}
			return nil
		}
		if pod != nil {
			// A deleted Job with a child needs independent, UID-checked cleanup.
			if metadata(pod)["deletionTimestamp"] != nil {
				return nil
			}
			if err := c.Kube.DeleteOwnedObject(ctx, project.PodResource, ns, str(metadata(pod), "name"), UID(pod)); err != nil {
				return fmt.Errorf("waiting for child cleanup")
			}
			return nil
		}
		if _, present, err := c.Kube.GetObject(ctx, project.JobResource, ns, name); err != nil || present {
			return fmt.Errorf("retirement not confirmed")
		}
		_, err := c.report(ctx, p, Report{Event: "retired"})
		return err
	}
	if !found || metadata(job)["deletionTimestamp"] != nil {
		return c.fail(ctx, p, "job_lost")
	}
	if p.Pair != nil && p.NodeRank == 0 {
		if err := c.ensurePeerPolicy(ctx, p); err != nil {
			return err
		}
	}
	if suspended(job) {
		if pod != nil || p.PodUID != "" {
			return fmt.Errorf("suspended Job has a child")
		}
		if err := CheckHome(ctx, c.Kube, p); err != nil {
			return err
		}
		// Publishing the initial Suspended status can race the first
		// optimistic patch. Reload and attest the same Job before retrying.
		for attempt := 0; attempt < 2; attempt++ {
			patch := obj{"metadata": obj{"uid": p.JobUID, "resourceVersion": metadata(job)["resourceVersion"]}, "spec": obj{"suspend": false}}
			_, err := c.Kube.PatchObject(ctx, project.JobResource, ns, name, patch)
			if err == nil {
				return nil
			}
			if attempt != 0 || !kube.IsConflict(err) {
				break
			}
			fresh, exists, err := c.Kube.GetObject(ctx, project.JobResource, ns, name)
			if err != nil || !exists || metadata(fresh)["deletionTimestamp"] != nil || MatchJob(p, fresh) != nil {
				break
			}
			if !suspended(fresh) {
				return nil
			}
			job = fresh
		}
		return fmt.Errorf("Job start not confirmed")
	}
	if pod == nil {
		if p.PodUID != "" {
			return c.fail(ctx, p, "pod_lost")
		}
		if time.Since(dispatchedAt(p)) > 90*time.Second {
			return c.fail(ctx, p, "schedule_failed")
		}
		return nil
	}
	r := podReport(p, pod, observed)
	r.PeerGPU = failurePeer(root, rank, r, pods, observed)
	if r.Event != "observed" && r.Reason != "schedule_failed" {
		// Logs are optional. A missing stream cannot hold a terminal Job.
		r.LogTail = c.tail(ctx, p, pod)
	}
	if r.Event == "observed" && p.PodUID != "" && (r.Node == "" || memberPlacement(p).Confirmed) && (r.LeaderIP == "" || p.Pair.LeaderIP == r.LeaderIP) {
		return nil
	}
	_, err = c.report(ctx, p, r)
	return err
}
