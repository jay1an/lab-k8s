// Package training builds the same fixed Job in the leader and validating webhook.
package training

import (
	_ "embed"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"path"
	"regexp"
	"slices"
	"strconv"
	"strings"
	"unicode"

	"lab.example.org/lab-runtime/internal/id"
	"lab.example.org/lab-runtime/internal/policy"
)

const (
	imagePrefix = "lab.local/gpu-dev@"
	Priority    = "lab-batch"
	IndexConfig = "lab-training-index-83e417b355d4"
	App         = "lab-training"
	Label       = "lab.example/training-id"
	Phase       = "lab.example/training-phase"
	Owner       = "lab.example/owner-id"
	Managed     = "lab.example/managed-by"
)

//go:embed runner.py
var runner string

type obj = map[string]any
type Plan = policy.TrainingPlan
type Report = policy.TrainingReport

var digest = regexp.MustCompile(`^[a-f0-9]{64}$`)

func ValidID(value string) bool {
	return id.Valid(value)
}
func Name(p Plan) string {
	name := "lab-" + p.Phase + "-" + p.ID
	if p.NodeRank == 1 {
		name += "-peer"
	}
	return name
}
func Namespace(p Plan) string { return policy.NamespaceFor(p.Owner) }
func pathAllowed(path string) bool {
	if len(path) > 384 || strings.ContainsAny(path, "\\:") || strings.IndexFunc(path, unicode.IsControl) >= 0 {
		return false
	}
	parts := strings.Split(path, "/")
	if len(parts) > 12 || strings.EqualFold(parts[0], "LabRuns") {
		return false
	}
	for _, c := range parts {
		if c == "" || len(c) > 160 || strings.TrimSpace(c) != c || strings.ContainsAny(c[:1], ".-~") {
			return false
		}
	}
	return true
}

func Valid(p Plan) bool {
	_, ok := validate(p)
	return ok
}

func validate(p Plan) (policy.TrainingProfile, bool) {
	if !validContract(p) || !validTopology(p) {
		return policy.TrainingProfile{}, false
	}
	return certifiedProfile(p)
}

func validContract(p Plan) bool {
	if !ValidID(p.ID) || !ValidID(p.Owner) || p.UID < 1000 || p.UID > 2147483646 || !policy.ValidTrainingVolume(p.Owner, p.Volume) ||
		!validHomePin(p) || (p.JobUID != "" && !ValidID(p.JobUID)) || (p.PodUID != "" && (!ValidID(p.PodUID) || p.JobUID == "")) ||
		p.Seconds <= 0 || p.Deadline.IsZero() {
		return false
	}
	s := p.Spec
	if !validSources(p) || !validResume(p) {
		return false
	}
	libraryRoot := s.PublicInput() && s.Input == "."
	if !pathAllowed(s.Project) || !pathAllowed(s.Script) || !strings.HasSuffix(s.Script, ".py") || (s.Input != "" && !libraryRoot && !pathAllowed(s.Input)) ||
		s.Minutes < 1 || s.Minutes > 1440 || !s.ValidBudget(s.CPU, s.MemoryGiB) || len(s.Args) > 64 {
		return false
	}
	n := 0
	for _, arg := range s.Args {
		if len(arg) > 512 || strings.IndexFunc(arg, unicode.IsControl) >= 0 {
			return false
		}
		n += len(arg)
	}
	if n > 4096 {
		return false
	}
	for i, claim := range p.Claims {
		if claim != "datasets" && claim != "models" || slices.Contains(p.Claims[:i], claim) {
			return false
		}
	}
	switch p.Phase {
	case "prepare":
		// CPU preflight needs exactly the requested library, never both.
		expected := 0
		if s.PublicInput() {
			expected = 1
		}
		return len(p.Claims) == expected && p.Seconds <= 300 && (p.Status == "preparing" || p.Status == "stopping")
	case "train":
		return p.Seconds <= s.Minutes*60 && digest.MatchString(p.Contract) &&
			(p.Status == "starting" || p.Status == "running" || p.Status == "stopping")
	}
	return false
}

func validResume(p Plan) bool {
	r := p.Spec.Resume
	if r == nil {
		return p.Checkpoint == nil
	}
	// The model, image and project must already have been pinned by Policy.
	// The CPU receipt can arrive while the prepare Job is being retired.
	if !r.Valid(p.Spec.Args) || r.JobID == p.ID || !digest.MatchString(p.Contract) ||
		p.Spec.GPUTypeID == "" || p.Spec.Environment == "" ||
		(p.Spec.ProjectSource == policy.ExampleSource && (r.Argument != "--resume" || r.Path != "")) {
		return false
	}
	if p.Phase == "prepare" && p.Checkpoint == nil {
		return true
	}
	return p.Checkpoint.Matches(r)
}

func taskLabels(p Plan) obj {
	return obj{"app": App, Managed: "lab-runtime", Owner: p.Owner, Label: p.ID, Phase: p.Phase}
}

func Build(p Plan, suspend bool) (obj, error) {
	profile, ok := validate(p)
	if !ok {
		return nil, fmt.Errorf("invalid training contract")
	}
	labels := taskLabels(p)
	home := policy.HomeClaimFor(p.Owner)
	spec := obj{"automountServiceAccountToken": false, "enableServiceLinks": false, "restartPolicy": "Never",
		"priorityClassName": Priority, "terminationGracePeriodSeconds": 10, "activeDeadlineSeconds": p.Seconds,
		"nodeSelector":    selectors(profile, memberPlacement(p)),
		"securityContext": obj{"runAsNonRoot": true, "runAsUser": p.UID, "runAsGroup": p.UID, "seccompProfile": obj{"type": "RuntimeDefault"}}}
	volumes := []obj{{"name": "tmp", "emptyDir": obj{"sizeLimit": "768Mi"}},
		{"name": "home", "persistentVolumeClaim": obj{"claimName": home}}}
	mounts := []obj{{"name": "tmp", "mountPath": "/tmp"}}
	controls := obj{"phase": p.Phase, "id": p.ID, "deadline": p.Deadline.Unix(), "spec": p.Spec}
	resources := obj{"cpu": "500m", "memory": "512Mi"}
	env := []obj{{"name": "HOME", "value": "/tmp"}, {"name": "PYTHONNOUSERSITE", "value": "1"}}
	if p.Exchange != nil && (p.Phase == "prepare" || p.Spec.InputSource == policy.ExchangeSource) {
		volumes = append(volumes, obj{"name": "exchange", "persistentVolumeClaim": obj{
			"claimName": p.Exchange.Claim(), "readOnly": true,
		}})
	}
	if p.Phase == "prepare" {
		if p.Spec.Resume != nil {
			controls["contract"] = p.Contract
		}
		if p.Spec.ProjectSource == policy.ExampleSource {
			controls["example"] = exampleScript(p.Spec)
		}
		env = append(env, obj{"name": "NVIDIA_VISIBLE_DEVICES", "value": "void"})
		mounts = append(mounts, obj{"name": "home", "mountPath": "/source"})
		if p.Exchange != nil {
			// Only the trusted copier can inspect the user's file tree.
			mounts = append(mounts, obj{"name": "exchange", "mountPath": "/exchange", "subPath": "files", "readOnly": true})
		}
		if p.Spec.Requirements && p.Spec.Resume == nil {
			mounts = append(mounts, obj{"name": "index-ca", "mountPath": "/etc/lab-index", "readOnly": true})
			volumes = append(volumes, obj{"name": "index-ca", "configMap": obj{"name": IndexConfig, "defaultMode": 292}})
		}
	} else {
		controls["contract"] = p.Contract
		resources["cpu"] = strconv.Itoa(p.Spec.CPU / p.Spec.Hosts())
		resources["memory"] = strconv.Itoa(p.Spec.MemoryGiB/p.Spec.Hosts()) + "Gi"
		resources["nvidia.com/gpu"] = strconv.Itoa(p.Spec.Cards() / p.Spec.Hosts())
		if p.Pair != nil {
			if p.NodeRank == 1 && p.Pair.LeaderIP == "" {
				return nil, fmt.Errorf("coordinator address unavailable")
			}
			controls["group"] = obj{"rank": p.NodeRank, "driver": p.Placement.Driver}
			address := obj{"name": "LAB_COORDINATOR_IP"}
			if p.NodeRank == 0 {
				address["valueFrom"] = obj{"fieldRef": obj{"fieldPath": "status.podIP", "apiVersion": "v1"}}
			} else {
				address["value"] = p.Pair.LeaderIP
			}
			env = append(env, address)
			// torch reverse-resolves numeric endpoints. Never contact an
			// external resolver or wait on the deliberately blocked service.
			spec["dnsPolicy"] = "None"
			spec["dnsConfig"] = obj{"nameservers": []string{"127.0.0.1"}}
		}
		if p.Placement != nil {
			// Only immutable data belongs in the Job contract. A later
			// node confirmation must not change the reconstructed Pod.
			controls["hardware"] = profile
		}
		spec["runtimeClassName"] = "lab-nvidia-workspace"
		mounts = append(mounts, obj{"name": "home", "mountPath": "/run/lab", "subPath": "LabRuns/" + p.ID})
		// Share only the CPU-attested checkpoint, never the old project or
		// the rest of Home. Both hosts get the same read-only selection.
		if c := p.Checkpoint; c != nil {
			controls["checkpoint"] = c
			mounts = append(mounts, obj{"name": "home", "mountPath": "/resume/" + path.Base(c.Path),
				"subPath": "LabRuns/" + p.Spec.Resume.JobID + "/project/" + c.Path, "readOnly": true})
		}
		if p.Spec.Input != "" {
			name, path := "home", p.Spec.Input
			if p.Spec.InputSource == policy.ExchangeSource {
				name, path = "exchange", "files/"+p.Spec.Input
			} else if p.Spec.PublicInput() {
				name = p.Spec.InputSource
			}
			input := obj{"name": name, "mountPath": "/input", "readOnly": true}
			if !p.Spec.PublicInput() || path != "." {
				input["subPath"] = path
			}
			mounts = append(mounts, input)
			// Preparation leaves an empty directory for an input inside the
			// project. Keep relative paths working without snapshotting data.
			if relative, nested := strings.CutPrefix(p.Spec.Input, p.Spec.Project+"/"); nested && p.Spec.InputSource == p.Spec.ProjectSource {
				mounts = append(mounts, obj{"name": name, "mountPath": "/run/lab/project/" + relative,
					"readOnly": true, "subPath": path})
			}
		}
		volumes = append(volumes, obj{"name": "shm", "emptyDir": obj{"medium": "Memory", "sizeLimit": "512Mi"}})
		mounts = append(mounts, obj{"name": "shm", "mountPath": "/dev/shm"})
	}
	for _, c := range p.Claims {
		mounts = append(mounts, obj{"name": c, "mountPath": "/" + c, "readOnly": true})
		volumes = append(volumes, obj{"name": c, "persistentVolumeClaim": obj{"claimName": c, "readOnly": true}})
	}
	data, err := json.Marshal(controls)
	if err != nil {
		return nil, err
	}
	requests := obj{"ephemeral-storage": "128Mi"}
	for k, v := range resources {
		requests[k] = v
	}
	resources["ephemeral-storage"] = "1Gi"
	spec["volumes"] = volumes
	spec["containers"] = []obj{{"name": "task", "image": imagePrefix + profile.ImageDigest, "imagePullPolicy": "Never",
		"command": []string{"/opt/py313/bin/python", "-I", "-B", "-c", runner, base64.StdEncoding.EncodeToString(data)},
		"env":     env, "workingDir": "/tmp", "resources": obj{"requests": requests, "limits": resources},
		"securityContext": obj{"allowPrivilegeEscalation": false, "readOnlyRootFilesystem": true, "capabilities": obj{"drop": []string{"ALL"}}},
		"volumeMounts":    mounts}}
	job := obj{"apiVersion": "batch/v1", "kind": "Job", "metadata": obj{"namespace": Namespace(p), "name": Name(p), "labels": labels},
		"spec": obj{"parallelism": 1, "completions": 1, "completionMode": "NonIndexed", "backoffLimit": 0, "podReplacementPolicy": "Failed",
			"suspend": suspend, "activeDeadlineSeconds": p.Seconds, "ttlSecondsAfterFinished": 3600,
			"template": obj{"metadata": obj{"labels": labels}, "spec": spec}}}
	// Kubernetes JSON and AdmissionReview use float64, []any and map[string]any.
	raw, err := json.Marshal(job)
	if err != nil {
		return nil, err
	}
	var result obj
	err = json.Unmarshal(raw, &result)
	return result, err
}
