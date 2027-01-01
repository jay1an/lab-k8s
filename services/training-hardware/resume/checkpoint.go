// Package resume defines the small part of the training contract used by
// both Policy and Runtime. A request never identifies a volume or a host.
package resume

import (
	"path"
	"regexp"
	"strings"
	"unicode"
	"unicode/utf8"
)

// Request points into the project copy of an earlier job. With Path omitted
// the trusted CPU stage must resolve an unambiguous checkpoint first.
type Request struct {
	JobID    string `json:"job_id"`
	Path     string `json:"path,omitempty"`
	Argument string `json:"argument"`
}

// Checkpoint is produced only by CPU preparation, never by a student script.
// SHA256 is the raw file digest or a canonical tree digest for a directory.
type Checkpoint struct {
	Path      string `json:"path"`
	Bytes     int64  `json:"bytes"`
	SHA256    string `json:"sha256"`
	Directory bool   `json:"directory,omitempty"`
}

var (
	job  = regexp.MustCompile("^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")
	sha  = regexp.MustCompile("^[a-f0-9]{64}$")
	step = regexp.MustCompile("^checkpoint-[0-9]{1,18}$")
	file = regexp.MustCompile(`(?i)\.(pt|pth|ckpt|safetensors|bin|pth\.tar|fsdp\.zip)$`)
	// A numbered shard is never a mountable checkpoint. Trainer also writes
	// ordinary-looking files whose siblings must travel together.
	shard       = regexp.MustCompile(`(?i)-[0-9]+-of-[0-9]+\.(pt|pth|ckpt|safetensors|bin|pth\.tar)$`)
	trainerPart = regexp.MustCompile(`(?i)^((pytorch_model|model|adapter_model)\.(bin|safetensors)|(optimizer|scheduler|scaler)\.pt|rng_state(_[0-9]+)?\.pth)$`)
	sensitive   = regexp.MustCompile(`(?i)^(credentials|secrets?|kubeconfig)(\.|$)`)
)

func validPath(value string, directory bool) bool {
	if value == "" || len(value) > 384 || !utf8.ValidString(value) || strings.ContainsAny(value, "\\:") ||
		strings.IndexFunc(value, func(r rune) bool { return !unicode.IsPrint(r) }) != -1 {
		return false
	}
	parts := strings.Split(value, "/")
	if len(parts) > 10 {
		return false
	}
	for _, name := range parts {
		if name == "" || len(name) > 160 || strings.TrimSpace(name) != name || strings.ContainsAny(name[:1], ".-~") ||
			strings.EqualFold(name, "LabRuns") || sensitive.MatchString(name) {
			return false
		}
	}
	if directory {
		return step.MatchString(path.Base(value))
	}
	name := path.Base(value)
	return file.MatchString(name) && !shard.MatchString(name) &&
		!(len(parts) > 1 && step.MatchString(parts[len(parts)-2]) && trainerPart.MatchString(name))
}

func (r *Request) Valid(args []string) bool {
	if r == nil || !job.MatchString(r.JobID) || r.JobID == "00000000-0000-0000-0000-000000000000" ||
		(r.Path != "" && !validPath(r.Path, false) && !validPath(r.Path, true)) {
		return false
	}
	switch r.Argument {
	case "env", "--resume", "--resume_from_checkpoint", "--resume-from-checkpoint", "--ckpt_path", "--checkpoint":
	default:
		return false
	}
	for _, arg := range args {
		name, _, _ := strings.Cut(arg, "=")
		switch name {
		case "--resume", "--resume_from_checkpoint", "--resume-from-checkpoint", "--ckpt_path", "--checkpoint":
			return false
		case "--":
			if r.Argument != "env" {
				return false
			}
		}
	}
	return true
}

func (c *Checkpoint) Matches(r *Request) bool {
	return c != nil && r != nil && c.Bytes > 0 && sha.MatchString(c.SHA256) &&
		(r.Path == "" || r.Path == c.Path) && validPath(c.Path, c.Directory)
}
