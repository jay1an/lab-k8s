package controller

import (
	"strings"
	"time"

	"lab.example.org/lab-runtime/internal/project"
)

// GeneratedAt records when namespace settings changed. Liveness comes from
// the controller lease and Policy reports. Always run server-side apply so
// field ownership, defaulting and corrections still happen on every pass.
func preserveProjectionTime(live, next map[string]any, now time.Time) {
	previous, desired := nestedMap(live, "metadata"), nestedMap(next, "metadata")
	if previous["name"] != desired["name"] || previous["deletionTimestamp"] != nil {
		return
	}
	old := nestedMap(previous, "annotations")
	stamp, _ := old[project.GeneratedAtAnno].(string)
	created, err := time.Parse("2006-01-02T15:04:05Z", stamp)
	if err != nil || created.IsZero() || created.After(now) {
		return
	}

	for _, field := range []string{"labels", "annotations"} {
		have, want := nestedMap(previous, field), nestedMap(desired, field)
		for key, value := range want {
			if key != project.GeneratedAtAnno && have[key] != value {
				return
			}
		}
		// Optional entries (including suspension, grants and exchanged
		// volumes) can disappear without changing any other field.
		for key := range have {
			if _, exists := want[key]; !exists && strings.HasPrefix(key, "lab.example/") {
				return
			}
		}
	}
	nestedMap(desired, "annotations")[project.GeneratedAtAnno] = stamp
}
