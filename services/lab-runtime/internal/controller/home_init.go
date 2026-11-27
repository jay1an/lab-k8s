package controller

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"strconv"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// ensureHomeInit runs a single controlled init Pod for a new empty claim. The
// Pod uses the registered UID/GID and fsGroup, writes and removes a probe file,
// and verifies its numeric owner; no recursive chown and no privileged
// workspace is involved. A Succeeded Pod is reported to Policy's init endpoint
// under the Home task lease.
func (c *Controller) ensureHomeInit(ctx context.Context, task *policy.HomeTask, claim, pvcUID, namespace string, uid, gid int64) (bool, error) {
	if c.HomeInitImage == "" {
		return false, c.reportHomeTask(ctx, policy.HomeTaskReport{
			TaskID: task.TaskID, CoderUserID: task.CoderUserID, Namespace: namespace,
			Attempt: task.Attempt, LeaseID: task.LeaseID, WorkerID: task.WorkerID,
			LeasedUntil: task.LeasedUntil, Status: "FAILED", Claim: claim,
			Enforce: "longhorn", BackendKind: "longhorn",
			ErrorCode: "init_image_missing", ErrorMessage: "operator Home init image is not configured", Retryable: true,
		})
	}
	name, pod := HomeInitPodObject(c.HomeInitImage, task, claim, pvcUID, namespace, uid, gid)
	observed, ok, err := c.Client.GetObject(ctx, project.PodResource, namespace, name)
	if err != nil {
		return false, fmt.Errorf("read home init pod: %w", err)
	}
	if ok {
		// A scheduled Pod already has spec.nodeName written by the scheduler.
		// Re-applying it would be rejected by admission; only observe it after
		// proving it belongs to this exact PVC/task/attempt and identity.
		if !homeInitPodMatches(observed, task, claim, pvcUID, uid, gid, c.HomeInitImage) {
			return false, fmt.Errorf("existing Home init Pod does not match the current task/PVC/identity")
		}
	} else {
		if _, err := c.Client.ApplyObject(ctx, "lab-runtime-home-init", project.PodResource, namespace, name, pod); err != nil {
			return false, fmt.Errorf("apply home init pod: %w", err)
		}
		observed, ok, err = c.Client.GetObject(ctx, project.PodResource, namespace, name)
		if err != nil {
			return false, fmt.Errorf("read home init pod: %w", err)
		}
		if !ok {
			return false, nil
		}
	}
	phase := stringValue(nestedMap(observed, "status")["phase"])
	switch phase {
	case "Succeeded":
		if err := c.StoragePolicy.InitHomeTask(ctx, task.TaskID, map[string]any{
			"owner_id": task.CoderUserID, "attempt": task.Attempt, "lease_id": task.LeaseID,
			"pvc_uid": pvcUID, "uid": uid, "gid": gid}); err != nil {
			var httpErr *policy.Error
			if errors.As(err, &httpErr) && (httpErr.Status == 409 || httpErr.Status == 410) {
				c.clearHomeTask(task.TaskID)
				return false, nil
			}
			return false, fmt.Errorf("report home init: %w", err)
		}
		_ = c.Client.DeleteObject(ctx, project.PodResource, namespace, name)
		return true, nil
	case "Failed":
		return false, c.reportHomeTask(ctx, policy.HomeTaskReport{
			TaskID: task.TaskID, CoderUserID: task.CoderUserID, Namespace: namespace,
			Attempt: task.Attempt, LeaseID: task.LeaseID, WorkerID: task.WorkerID,
			LeasedUntil: task.LeasedUntil, Status: "FAILED", Claim: claim,
			Enforce: "longhorn", BackendKind: "longhorn",
			ErrorCode: "init_failed", ErrorMessage: "controlled Home initialization failed", Retryable: true,
		})
	default:
		return false, nil
	}
}

// HomeInitPodObject is the single producer for the controlled init Pod. Its
// name is bound to the PVC instance and task attempt, and its labels carry the
// registered UID/GID (decimal) required by admission.
func HomeInitPodObject(image string, task *policy.HomeTask, claim, pvcUID, namespace string, uid, gid int64) (string, map[string]any) {
	sum := sha256.Sum256([]byte(pvcUID + "|" + task.TaskID + "|" + strconv.Itoa(task.Attempt)))
	name := "home-init-" + plainUUID(task.CoderUserID) + "-" + hex.EncodeToString(sum[:4])
	labels := map[string]any{
		"lab.example/owner-id": task.CoderUserID, "lab.example/home-init": "true",
		"lab.example/home-claim": claim, "lab.example/pvc-uid": pvcUID,
		"lab.example/home-task-id": task.TaskID, "lab.example/home-attempt": strconv.Itoa(task.Attempt),
		"lab.example/home-uid": strconv.FormatInt(uid, 10), "lab.example/home-gid": strconv.FormatInt(gid, 10),
	}
	script := `LAB_HOME=/home
#!/bin/sh
# R26 workspace startup: normalize the trusted personal Home/dev as the
# registered non-root user. Preserve all data; never chown/chmod recursively.
set -eu
(
home="$LAB_HOME"
dev="$home/dev"

lock_acquire() {
  lock="$home/.r26-dev-repair.lock"
  if command -v flock >/dev/null 2>&1; then
    exec 9>"$lock"
    flock -w 10 9 || { echo "R26: dev repair lock timeout" >&2; exit 1; }
  else
    lock_dir="$home/.r26-dev-repair.lock.d"
    n=0
    while ! mkdir "$lock_dir" 2>/dev/null; do
      n=$((n + 1))
      if [ "$n" -ge 10 ]; then
        now="$(date +%s)"
        mtime="$(stat -c %Y "$lock_dir" 2>/dev/null || echo "$now")"
        if [ $((now - mtime)) -ge 60 ]; then
          rmdir "$lock_dir" 2>/dev/null || true
          continue
        fi
        echo "R26: dev repair lock timeout" >&2
        exit 1
      fi
      sleep 1
    done
    trap 'rmdir "$lock_dir" 2>/dev/null || true' EXIT INT TERM HUP
  fi
}

if [ -L "$dev" ]; then
  echo "R26: refusing symlink Home/dev" >&2
  exit 1
fi
if [ -e "$dev" ]; then
  [ -d "$dev" ] || { echo "R26: Home/dev is not a directory" >&2; exit 1; }
  if [ ! -w "$dev" ]; then
    # Only the legacy repair takes the lock; usable dirs never block startup.
    lock_acquire
    # Re-check under the lock so a second initializer cannot move the writable
    # dev that the first one just installed.
    if [ -e "$dev" ] && [ ! -w "$dev" ]; then
      [ -d "$dev" ] || { echo "R26: Home/dev is not a directory" >&2; exit 1; }
      entries="$(find "$dev" -mindepth 1 -maxdepth 1 -print -quit)" || {
        echo "R26: cannot enumerate Home/dev; preserving it" >&2
        exit 1
      }
      [ -z "$entries" ] || {
        echo "R26: Home/dev is not writable and not empty; administrator repair required" >&2
        exit 1
      }
      # A user's intentional 0555 empty dir is not a legacy root dir.
      [ "$(stat -c %u "$dev")" = 0 ] || {
        echo "R26: Home/dev is not writable and is not a root-owned legacy dir" >&2
        exit 1
      }
      backup="$(mktemp -d "$home/.dev-before-r26-XXXXXXXX")"
      rmdir "$backup"
      if mv -T "$dev" "$backup"; then
        mkdir -m 700 "$dev" || { [ -d "$dev" ] && [ -w "$dev" ] || exit 1; }
      else
        [ -d "$dev" ] && [ -w "$dev" ] || { echo "R26: cannot replace legacy Home/dev" >&2; exit 1; }
        [ -e "$backup" ] && { echo "R26: backup path collision" >&2; exit 1; }
      fi
    fi
  fi
else
  mkdir -m 700 "$dev" || { [ -d "$dev" ] && [ -w "$dev" ] || exit 1; }
fi

# Unique probe name: PIDs are not unique across containers sharing this Home.
probe="$(mktemp -d "$dev/.lab-home-init-XXXXXXXX")"
owner="$(stat -c %u "$probe")"
group="$(stat -c %g "$probe")"
rmdir "$probe"
[ "$owner" = "$(id -u)" ] && [ "$group" = "$(id -g)" ] || {
  echo "R26: Home/dev probe ownership is not the registered identity" >&2
  exit 1
}
)
`

	return name, map[string]any{
		"apiVersion": "v1", "kind": "Pod",
		"metadata": map[string]any{"name": name, "namespace": namespace, "labels": labels},
		"spec": map[string]any{
			"restartPolicy":                "Never",
			"automountServiceAccountToken": false,
			"nodeSelector":                 map[string]any{"lab.example/role": "compute"},
			"securityContext":              map[string]any{"runAsNonRoot": true, "runAsUser": uid, "runAsGroup": gid, "fsGroup": gid, "seccompProfile": map[string]any{"type": "RuntimeDefault"}},
			"containers": []any{map[string]any{
				"name": "init-check", "image": image, "imagePullPolicy": "IfNotPresent",
				"workingDir": "/",
				"command":    []any{"/bin/sh", "-c", script},
				"securityContext": map[string]any{"runAsNonRoot": true, "runAsUser": uid, "runAsGroup": gid,
					"allowPrivilegeEscalation": false, "privileged": false, "readOnlyRootFilesystem": true,
					"capabilities": map[string]any{"drop": []any{"ALL"}}},
				"resources": map[string]any{
					"requests": map[string]any{"cpu": "100m", "memory": "128Mi"},
					"limits":   map[string]any{"cpu": "100m", "memory": "128Mi"}},
				"volumeMounts": []any{map[string]any{"name": "home", "mountPath": "/home"}},
			}},
			"volumes": []any{map[string]any{"name": "home", "persistentVolumeClaim": map[string]any{"claimName": claim}}},
		},
	}
}

// homeInitPodMatches proves an already scheduled Pod belongs to this exact
// PVC instance/task attempt and registered identity. It deliberately ignores
// spec.nodeName: observing the scheduler's field is not re-applying it.
func homeInitPodMatches(pod map[string]any, task *policy.HomeTask, claim, pvcUID string, uid, gid int64, image string) bool {
	meta := nestedMap(pod, "metadata")
	labels := nestedMap(meta, "labels")
	if stringValue(labels["lab.example/owner-id"]) != task.CoderUserID ||
		stringValue(labels["lab.example/home-claim"]) != claim ||
		stringValue(labels["lab.example/pvc-uid"]) != pvcUID ||
		stringValue(labels["lab.example/home-task-id"]) != task.TaskID ||
		stringValue(labels["lab.example/home-attempt"]) != strconv.Itoa(task.Attempt) ||
		stringValue(labels["lab.example/home-uid"]) != strconv.FormatInt(uid, 10) ||
		stringValue(labels["lab.example/home-gid"]) != strconv.FormatInt(gid, 10) {
		return false
	}
	containers := nestedMap(pod, "spec")["containers"]
	list, _ := containers.([]any)
	if len(list) != 1 {
		return false
	}
	container, _ := list[0].(map[string]any)
	if stringValue(container["image"]) != image {
		return false
	}
	sc := nestedMap(container, "securityContext")
	return intValue(sc["runAsUser"]) == uid && intValue(sc["runAsGroup"]) == gid &&
		sc["runAsNonRoot"] == true && sc["privileged"] == false
}

func intValue(v any) int64 {
	switch n := v.(type) {
	case float64:
		return int64(n)
	case int64:
		return n
	case int:
		return int64(n)
	}
	return -1
}

func plainUUID(id string) string {
	out := ""
	for _, r := range id {
		if r != '-' {
			out += string(r)
		}
	}
	return out
}
