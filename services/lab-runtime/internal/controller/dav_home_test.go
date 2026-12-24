package controller

import (
	"encoding/json"
	"os"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
)

func TestPersonalDAVRequiresBoundHome(t *testing.T) {
	const ex = "00000000-0000-0000-0000-000000000065"
	const handle = "pvc-22222222-2222-4222-8222-222222222222"
	user := r50ExchangeState("ready", ex, "pvc-"+ex).Users[0]
	user.Home.Claim = policy.HomeClaimFor(user.UserID)
	user.Home.Volume = handle
	user.Home.Initialized = true
	user.Home.Ready = true
	user.Home.Namespace = user.Namespace
	user.Home.StorageClass = "lab-home-longhorn"
	image := "lab.local/lab-exchange-dav@sha256:" + strings.Repeat("b", 64)
	b, err := os.ReadFile("../davrelease/release.json")
	if err != nil {
		t.Fatal(err)
	}
	var layout map[string]any
	if err = json.Unmarshal(b, &layout); err != nil {
		t.Fatal(err)
	}
	_, _, pod := davChainFixture(t)
	spec := davMap(pod["spec"])
	spec["initContainers"] = []any{layout["init"]}
	volumes := append(asSlice(spec["volumes"]), asSlice(layout["volumes"])...)
	spec["volumes"] = append(volumes, map[string]any{"name": "personal", "persistentVolumeClaim": map[string]any{"claimName": user.Home.Claim}})
	app := davMap(asSlice(spec["containers"])[0])
	app["volumeMounts"] = append(asSlice(app["volumeMounts"]), asSlice(layout["mounts"])...)
	app["command"] = layout["command"]
	app["args"] = append(asSlice(app["args"]), "--home-source="+handle)
	for _, check := range []string{"ok", "volume", "uid", "claim", "ready", "namespace", "storage-class", "installed", "unapproved"} {
		entry := user
		s := davClone(spec)
		switch check {
		case "volume":
			entry.Home.Volume = "pvc-" + ex
		case "uid":
			entry.Home.UID = nil
		case "claim":
			entry.Home.Claim = "home-whatever"
		case "ready":
			entry.Home.Ready = false
		case "namespace":
			entry.Home.Namespace = ""
		case "storage-class":
			entry.Home.StorageClass = "other"
		case "installed":
			entry.Home.Initialized = false
		case "unapproved":
			davMap(asSlice(s["initContainers"])[0])["image"] = "other"
		}
		if davPodSpecValid(s, entry, image, true) != (check == "ok") {
			t.Error(check)
		}
	}
}
