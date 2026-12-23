package homebackup

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"time"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/project"
)

var (
	homePVCResource     = kube.Core("persistentvolumeclaims")
	homePVResource      = kube.Core("persistentvolumes")
	longhornVolResource = kube.GroupVersion("longhorn.io", "v1beta2", "volumes")
	longhornJobResource = kube.GroupVersion("longhorn.io", "v1beta2", "recurringjobs")
	longhornBackupRes   = kube.GroupVersion("longhorn.io", "v1beta2", "backups")
)

// KubeReader is the read-only subset used by a scan.
type KubeReader interface {
	GetObject(context.Context, kube.Resource, string, string) (map[string]any, bool, error)
	ListObjects(context.Context, kube.Resource, string, string) ([]map[string]any, error)
	ListObjectsPresent(context.Context, kube.Resource, string, string) ([]map[string]any, bool, error)
}

// Reporter sends one resolved snapshot. Production implementations must use the
// storage identity; the collector never falls back to a runtime token.
type Reporter interface {
	ReportScheduledObservation(context.Context, Observation) error
}

// Collector reads the current Home binding and sends at most one observation per
// scan. It runs only in the opt-in leader loop.
type Collector struct {
	Reader            KubeReader
	Reporter          Reporter
	LonghornNamespace string
	roundBackups      func() ([]map[string]any, error)
}

func (c *Collector) namespace() string {
	if c.LonghornNamespace == "" {
		return "longhorn-system"
	}
	return c.LonghornNamespace
}

// startRound returns a private copy for one observer pass. Never cache across
// passes. This also prevents repeated list attempts during a storage outage.
func (c *Collector) startRound(ctx context.Context) *Collector {
	round := *c
	round.roundBackups = sync.OnceValues(func() ([]map[string]any, error) {
		return c.backups(ctx)
	})
	return &round
}

func (c *Collector) backups(ctx context.Context) ([]map[string]any, error) {
	if c.roundBackups != nil {
		return c.roundBackups()
	}
	items, present, err := c.Reader.ListObjectsPresent(ctx, longhornBackupRes, c.namespace(), "")
	if err != nil {
		return nil, fmt.Errorf("list Longhorn backups: %w", err)
	}
	if !present {
		return nil, fmt.Errorf("Longhorn backups list is missing or null")
	}
	return items, nil
}

// ScanTarget is one trusted current Home binding.
type ScanTarget struct {
	PlatformDaily bool
	OwnerID       string
	Namespace     string
	Claim         string
	ObservedAt    time.Time
}

// Scan collects one Home binding. Any read error, missing/inconsistent binding,
// or serialization error aborts without sending, so an existing Policy snapshot
// is not overwritten by a partial scan.
func (c *Collector) Scan(ctx context.Context, target ScanTarget) (Observation, error) {
	if c.Reader == nil || c.Reporter == nil {
		return Observation{}, fmt.Errorf("collector reader/reporter is not configured")
	}
	if target.ObservedAt.IsZero() {
		return Observation{}, fmt.Errorf("scan observed_at is required")
	}
	cns := c.namespace()
	pvc, ok, err := c.Reader.GetObject(ctx, homePVCResource, target.Namespace, target.Claim)
	if err != nil {
		return Observation{}, fmt.Errorf("read Home PVC: %w", err)
	}
	if !ok {
		return Observation{}, fmt.Errorf("Home PVC is missing")
	}
	meta := nestedStringMap(pvc, "metadata")
	if owner := stringAt(meta, "labels", project.OwnerIDLabel); owner != target.OwnerID {
		return Observation{}, fmt.Errorf("Home PVC owner does not match")
	}
	pvcUID := stringAt(meta, "uid")
	pvName := stringAt(pvc, "spec", "volumeName")
	if pvcUID == "" || pvName == "" || stringAt(pvc, "status", "phase") != "Bound" {
		return Observation{}, fmt.Errorf("Home PVC is not bound")
	}
	pv, ok, err := c.Reader.GetObject(ctx, homePVResource, "", pvName)
	if err != nil {
		return Observation{}, fmt.Errorf("read Home PV: %w", err)
	}
	if !ok {
		return Observation{}, fmt.Errorf("Home PV is missing")
	}
	if stringAt(pv, "spec", "claimRef", "uid") != pvcUID || stringAt(pv, "spec", "claimRef", "name") != target.Claim {
		return Observation{}, fmt.Errorf("PV claimRef does not match current PVC")
	}
	handle := stringAt(pv, "spec", "csi", "volumeHandle")
	if stringAt(pv, "spec", "csi", "driver") != "driver.longhorn.io" || handle == "" {
		return Observation{}, fmt.Errorf("PV is not Longhorn CSI")
	}
	volume, err := c.findVolume(ctx, cns, handle, target.Namespace, target.Claim, pvName)
	if err != nil {
		return Observation{}, err
	}
	volumeName := stringAt(volume, "metadata", "name")
	volumeOwner := stringAt(volume, "metadata", "labels", project.OwnerIDLabel)
	if volumeOwner != "" && volumeOwner != target.OwnerID {
		return Observation{}, fmt.Errorf("Longhorn volume owner mismatch")
	}
	jobName := JobNameForOwner(target.OwnerID)
	group := GroupName(target.OwnerID, pvcUID)
	if target.PlatformDaily {
		jobName, group = dailyJob, dailyGroup
	}
	job, ok, err := c.Reader.GetObject(ctx, longhornJobResource, cns, jobName)
	if err != nil {
		return Observation{}, fmt.Errorf("read RecurringJob: %w", err)
	}
	if !ok {
		return Observation{}, fmt.Errorf("RecurringJob is missing")
	}
	if owner := stringAt(job, "metadata", "labels", project.OwnerIDLabel); owner != "" && owner != target.OwnerID {
		return Observation{}, fmt.Errorf("RecurringJob owner mismatch")
	}
	if target.PlatformDaily {
		if err := checkDailyBinding(target, pvc, pv, volume, job); err != nil {
			return Observation{}, err
		}
	}
	if !groupsContain(job, group) {
		return Observation{}, fmt.Errorf("RecurringJob does not select the current binding group")
	}
	volLabels := stringMapAt(volume, "metadata", "labels")
	if volLabels["recurring-job-group.longhorn.io/"+group] != "enabled" {
		return Observation{}, fmt.Errorf("current volume is not selected by the binding group")
	}
	backups, err := c.backups(ctx)
	if err != nil {
		return Observation{}, err
	}
	records := make([]Backup, 0, len(backups))
	for _, obj := range backups {
		if target.PlatformDaily {
			b, ok, err := dailyBackup(obj, volume, target, pvName)
			if err != nil {
				return Observation{}, err
			}
			if ok {
				records = append(records, b)
			}
		} else {
			records = append(records, longhornBackup(obj, target.ObservedAt))
		}
	}
	j := Job{Name: jobName, OwnerID: target.OwnerID, Groups: []string{group},
		SpecLabels: stringMapAt(job, "spec", "labels")}
	v := Volume{Name: volumeName, UID: stringAt(volume, "metadata", "uid"), Labels: volLabels,
		Binding: Binding{Namespace: target.Namespace, PVCName: target.Claim, PVName: pvName,
			PVCUID: pvcUID, Volume: volumeName}}
	obs, err := buildObservation(j, v, records, target.ObservedAt, target.PlatformDaily)
	if err != nil {
		return Observation{}, err
	}
	if err := c.Reporter.ReportScheduledObservation(ctx, obs); err != nil {
		return obs, fmt.Errorf("report scheduled observation: %w", err)
	}
	return obs, nil
}

func (c *Collector) findVolume(ctx context.Context, namespace, handle, userNS, claim, pvName string) (map[string]any, error) {
	obj, ok, err := c.Reader.GetObject(ctx, longhornVolResource, namespace, handle)
	if err != nil {
		return nil, fmt.Errorf("read Longhorn volume: %w", err)
	}
	if ok && stringAt(obj, "metadata", "name") == handle {
		status := nestedStringMap(obj, "status", "kubernetesStatus")
		if anyFieldConflicts(status, "namespace", userNS) || anyFieldConflicts(status, "pvcName", claim) || anyFieldConflicts(status, "pvName", pvName) {
			return nil, fmt.Errorf("Longhorn volume binding contradicts current PVC/PV")
		}
		return obj, nil
	}
	list, err := c.Reader.ListObjects(ctx, longhornVolResource, namespace, "")
	if err != nil {
		return nil, fmt.Errorf("list Longhorn volumes: %w", err)
	}
	var matches []map[string]any
	for _, candidate := range list {
		name := stringAt(candidate, "metadata", "name")
		if name == "" || !strings.HasPrefix(handle, name) || len(name) < 8 {
			continue
		}
		status := nestedStringMap(candidate, "status", "kubernetesStatus")
		if stringAt(status, "namespace") == userNS && stringAt(status, "pvcName") == claim && stringAt(status, "pvName") == pvName {
			matches = append(matches, candidate)
		}
	}
	if len(matches) != 1 {
		return nil, fmt.Errorf("Longhorn volume for current binding is missing or ambiguous (%d matches)", len(matches))
	}
	return matches[0], nil
}

func anyFieldConflicts(status map[string]any, key, want string) bool {
	got, _ := status[key].(string)
	return got != "" && got != want
}

// GroupName is the Runtime owner+PVC binding selector.
func GroupName(ownerID, pvcUID string) string {
	sum := sha256.Sum256([]byte(pvcUID))
	return JobNameForOwner(ownerID) + "-" + hex.EncodeToString(sum[:4])
}

func groupsContain(job map[string]any, group string) bool {
	raw, _ := nestedValue(job, "spec", "groups").([]any)
	for _, item := range raw {
		if s, _ := item.(string); s == group {
			return true
		}
	}
	return false
}

func longhornBackup(obj map[string]any, observed time.Time) Backup {
	labels := stringMapAt(obj, "metadata", "labels")
	specLabels := stringMapAt(obj, "spec", "labels")
	for k, v := range labels {
		if _, ok := specLabels[k]; !ok {
			specLabels[k] = v
		}
	}
	owner := labels[project.OwnerIDLabel]
	if owner == "" {
		owner = specLabels[project.OwnerIDLabel]
	}
	state := stringAt(obj, "status", "state")
	return Backup{Name: stringAt(obj, "metadata", "name"), UID: stringAt(obj, "metadata", "uid"),
		OwnerID: owner, SpecLabels: specLabels, ObservedAt: observed.UTC().Format(time.RFC3339Nano),
		VolumeName:   firstNonEmpty(stringAt(obj, "status", "volumeName"), stringAt(obj, "spec", "volumeName")),
		SnapshotName: firstNonEmpty(stringAt(obj, "status", "snapshotName"), stringAt(obj, "spec", "snapshotName")),
		State:        state, Error: stringAt(obj, "status", "error"),
		BackupCreatedAt: stringAt(obj, "status", "backupCreatedAt"), LastSyncedAt: stringAt(obj, "status", "lastSyncedAt")}
}

// HTTPReporter uses an explicit storage bearer token. It never substitutes a
// runtime identity and never logs the response body.
type HTTPReporter struct {
	BaseURL string
	Token   string
	HTTP    *http.Client
}

func (r HTTPReporter) ReportScheduledObservation(ctx context.Context, obs Observation) error {
	if r.Token == "" {
		return fmt.Errorf("storage identity is required")
	}
	body, err := json.Marshal(obs)
	if err != nil {
		return err
	}
	client := r.HTTP
	if client == nil {
		client = &http.Client{Timeout: 15 * time.Second}
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, strings.TrimSuffix(r.BaseURL, "/")+"/internal/v1/storage/home/backups/observations", bytes.NewReader(body))
	if err != nil {
		return err
	}
	req.Header.Set("Authorization", "Bearer "+r.Token)
	req.Header.Set("Content-Type", "application/json")
	resp, err := client.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return fmt.Errorf("scheduled observation returned HTTP %d", resp.StatusCode)
	}
	return nil
}

func firstNonEmpty(values ...string) string {
	for _, v := range values {
		if v != "" {
			return v
		}
	}
	return ""
}
func stringAt(obj map[string]any, path ...string) string {
	var cur any = obj
	for _, key := range path {
		m, ok := cur.(map[string]any)
		if !ok {
			return ""
		}
		cur = m[key]
	}
	s, _ := cur.(string)
	return s
}
func stringMapAt(obj map[string]any, path ...string) map[string]string {
	var cur any = obj
	for _, key := range path {
		m, ok := cur.(map[string]any)
		if !ok {
			return map[string]string{}
		}
		cur = m[key]
	}
	out := map[string]string{}
	m, ok := cur.(map[string]any)
	if !ok {
		return out
	}
	for k, v := range m {
		if s, ok := v.(string); ok {
			out[k] = s
		}
	}
	return out
}
func nestedStringMap(obj map[string]any, path ...string) map[string]any {
	var cur any = obj
	for _, key := range path {
		m, ok := cur.(map[string]any)
		if !ok {
			return map[string]any{}
		}
		cur = m[key]
	}
	m, _ := cur.(map[string]any)
	return m
}
func nestedValue(obj map[string]any, path ...string) any {
	var cur any = obj
	for _, key := range path {
		m, ok := cur.(map[string]any)
		if !ok {
			return nil
		}
		cur = m[key]
	}
	return cur
}
