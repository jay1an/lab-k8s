// Package davrelease validates the one pinned offline extension shared by
// admission and the controller. The returned base must still pass all
// original DAV checks. The installer cannot see any claim or credential.
package davrelease

import (
	_ "embed"
	"encoding/json"
	"errors"
	"maps"
	"reflect"
	"regexp"
	"strings"
)

//go:embed release.json
var source []byte

type object = map[string]any

var layout struct {
	Command []any
	Init    object
	Volumes []any
	Mounts  []any
}

func init() {
	if err := json.Unmarshal(source, &layout); err != nil {
		panic(err)
	}
}

var handlePattern = regexp.MustCompile("^pvc-[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$")
var errInvalid = errors.New("personal DAV needs the pinned installer, binary and owner volume")

func list(v any) []any { a, _ := v.([]any); return a }

// Base projects the verified extension back to the original three-volume
// DAV specification without modifying the request or any informer object.
// An empty handle means a legacy server, which must not have extra mounts.
func Base(spec object, claim string) (object, string, error) {
	init := list(spec["initContainers"])
	if len(init) == 0 {
		return spec, "", nil
	}
	if claim == "" || len(init) != 1 || !reflect.DeepEqual(init[0], layout.Init) {
		return nil, "", errInvalid
	}
	volumes := list(spec["volumes"])
	root := object{"name": "personal", "persistentVolumeClaim": object{"claimName": claim}}
	if len(volumes) != 6 || !reflect.DeepEqual(volumes[3:5], layout.Volumes) || !reflect.DeepEqual(volumes[5], root) {
		return nil, "", errInvalid
	}
	containers := list(spec["containers"])
	if len(containers) != 1 {
		return nil, "", errInvalid
	}
	app, _ := containers[0].(object)
	mounts := list(app["volumeMounts"])
	args := list(app["args"])
	if len(mounts) != 5 || !reflect.DeepEqual(mounts[3:], layout.Mounts) ||
		!reflect.DeepEqual(app["command"], layout.Command) || len(args) != 9 {
		return nil, "", errInvalid
	}
	for _, key := range []string{"env", "envFrom", "lifecycle", "workingDir", "volumeDevices", "stdin", "tty"} {
		if _, present := app[key]; present {
			return nil, "", errInvalid
		}
	}
	last, _ := args[8].(string)
	handle, ok := strings.CutPrefix(last, "--home-source=")
	if !ok || !handlePattern.MatchString(handle) {
		return nil, "", errInvalid
	}
	c := maps.Clone(app)
	delete(c, "command")
	c["args"] = args[:8:8]
	c["volumeMounts"] = mounts[:3:3]
	base := maps.Clone(spec)
	delete(base, "initContainers")
	base["volumes"] = volumes[:3:3]
	base["containers"] = []any{c}
	return base, handle, nil
}
