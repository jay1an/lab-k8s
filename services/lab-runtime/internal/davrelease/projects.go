package davrelease

import (
	_ "embed"
	"encoding/json"
	"maps"
	"reflect"
	"regexp"
	"strconv"
	"strings"
)

// This manifest is also the publisher's input. Unlike a combined service,
// this mode has no experiment disk, no /data route and no legacy executable.
//
//go:embed projects.json
var projects []byte

var (
	idMatch    = regexp.MustCompile("^[a-f0-9]{32}$")
	claimMatch = regexp.MustCompile("^home-[a-f0-9]{32}$")
)

// Projects is a lease for exactly one owner, Home PV and POSIX identity.
type Projects struct {
	ID, Claim, Handle string
	UID               int64
}

// Pod returns an independent copy of the approved spec. Only validated
// identifiers reach the template. The actual base image is pinned too.
func (p Projects) Pod() (object, error) {
	if !idMatch.MatchString(p.ID) || !claimMatch.MatchString(p.Claim) ||
		!handlePattern.MatchString(p.Handle) || p.UID < 200000 || p.UID > 999999 {
		return nil, errInvalid
	}
	uid := strconv.FormatInt(p.UID, 10)
	r := strings.NewReplacer(`"@UID@"`, uid, "@UID@", uid, "@SID@", p.ID, "@HANDLE@", p.Handle, "@CLAIM@", p.Claim)
	var result struct{ Pod object }
	if err := json.Unmarshal([]byte(r.Replace(string(projects))), &result); err != nil || result.Pod == nil {
		return nil, errInvalid
	}
	return result.Pod, nil
}

// Match also checks fields not parsed by the normal workspace validator.
// Allow only the known server defaults on Pods, never on controller templates.
func (p Projects) Match(spec object, image string, pod, scheduled bool) bool {
	expected, err := p.Pod()
	if err != nil || image == "" || expected["containers"].([]any)[0].(object)["image"] != image {
		return false
	}
	if pod {
		spec = maps.Clone(spec)
		if scheduled {
			delete(spec, "nodeName")
		}
		for k, v := range podDefaults {
			if reflect.DeepEqual(spec[k], v) {
				delete(spec, k)
			}
		}
	}
	return reflect.DeepEqual(expected, spec)
}

var podDefaults = object{
	"serviceAccountName": "default", "serviceAccount": "default",
	"preemptionPolicy": "PreemptLowerPriority", "priority": float64(0),
	"tolerations": []any{
		object{"key": "node.kubernetes.io/not-ready", "operator": "Exists", "effect": "NoExecute", "tolerationSeconds": float64(300)},
		object{"key": "node.kubernetes.io/unreachable", "operator": "Exists", "effect": "NoExecute", "tolerationSeconds": float64(300)},
	},
}
