package controller

import (
	"context"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

func r45User(id, ns, claim, volume string) (policy.User, map[string]map[string]any) {
	uid, gid := int64(10001), int64(10001)
	u := policy.User{UserID: id, Username: "u", Namespace: ns,
		Home: policy.HomeProjection{Claim: claim, Ready: true, BackendKind: "longhorn",
			StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io", UID: &uid, GID: &gid}}
	pvName := "pv-" + volume[:min(8, len(volume))]
	pvcPath := "/api/v1/namespaces/" + ns + "/persistentvolumeclaims/" + claim
	volPath := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/" + volume
	return u, map[string]map[string]any{
		pvcPath: {"metadata": map[string]any{"name": claim, "uid": "pvc-" + id[:8], "labels": map[string]any{project.OwnerIDLabel: id, "existing": "keep"}},
			"spec": map[string]any{"volumeName": pvName}, "status": map[string]any{"phase": "Bound"}},
		"pv/" + pvName: {"metadata": map[string]any{"name": pvName}, "spec": map[string]any{
			"claimRef": map[string]any{"name": claim, "uid": "pvc-" + id[:8]},
			"csi":      map[string]any{"driver": "driver.longhorn.io", "volumeHandle": volume}}},
		volPath: {"metadata": map[string]any{"name": volume, "uid": "vol-" + id[:8], "labels": map[string]any{"existing": "keep"}}},
	}
}

func min(a, b int) int {
	if a < b {
		return a
	}
	return b
}

func TestR45TwoOwnersGetDistinctVolumeSelection(t *testing.T) {
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{}}
	ctrl := newController(t, api, &fakePolicy{})
	ctrl.LonghornNamespace = "longhorn-system"
	u1, o1 := r45User("11111111-1111-4111-8111-111111111111", "coder-u-one", "home-one", "vol-one")
	u2, o2 := r45User("22222222-2222-4222-8222-222222222222", "coder-u-two", "home-two", "vol-two")
	u1.Home.BackupEnabled, u1.Home.BackupFrequency = true, "daily"
	u2.Home.BackupEnabled, u2.Home.BackupFrequency = true, "weekly"
	for k, v := range o1 {
		api.getObjects[k] = v
	}
	for k, v := range o2 {
		api.getObjects[k] = v
	}
	for _, u := range []policy.User{u1, u2} {
		if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
			t.Fatal(err)
		}
	}
	base := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/recurringjobs/"
	var jobs []map[string]any
	for p, obj := range api.applies {
		if strings.HasPrefix(p, base) {
			jobs = append(jobs, obj)
		}
	}
	if len(jobs) != 2 {
		t.Fatalf("jobs=%d", len(jobs))
	}
	groups := map[string]bool{}
	for _, j := range jobs {
		g, _ := nestedMap(j, "spec")["groups"].([]any)
		if len(g) != 1 || g[0] == "lab-home" {
			t.Fatalf("common/empty group: %+v", g)
		}
		groups[g[0].(string)] = true
	}
	if len(groups) != 2 {
		t.Fatalf("groups=%v", groups)
	}
	for _, vol := range []string{"vol-one", "vol-two"} {
		path := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/" + vol
		body := api.applied(path)
		labels := nestedMap(nestedMap(body, "metadata"), "labels")
		if len(labels) != 1 {
			t.Fatalf("label merge patch must carry only the new group: %v", labels)
		}
		if _, ok := body["spec"]; ok {
			t.Fatal("label patch carried spec")
		}
		if _, ok := body["status"]; ok {
			t.Fatal("label patch carried status")
		}
	}
}

func TestR45BackendShortenedVolumeAndPVCExistingLabels(t *testing.T) {
	id := "33333333-3333-4333-8333-333333333333"
	ns := "coder-u-short"
	claim := "home-short"
	full := strings.Repeat("long-volume-", 6)
	short := full[:40]
	u, _ := r45User(id, ns, claim, full)
	u.Home.BackupEnabled, u.Home.BackupFrequency = true, "daily"
	base := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/"
	objects := map[string]map[string]any{
		"/api/v1/namespaces/" + ns + "/persistentvolumeclaims/" + claim: {"metadata": map[string]any{"name": claim, "uid": "pvc-short", "labels": map[string]any{project.OwnerIDLabel: id, "recurring-job.longhorn.io/source": "enabled", "existing": "keep"}}, "spec": map[string]any{"volumeName": "pv-short"}, "status": map[string]any{"phase": "Bound"}},
		"pv/pv-short": {"spec": map[string]any{"claimRef": map[string]any{"name": claim, "uid": "pvc-short"}, "csi": map[string]any{"driver": "driver.longhorn.io", "volumeHandle": full}}},
	}
	candidate := map[string]any{"metadata": map[string]any{"name": short, "uid": "short-uid", "labels": map[string]any{"existing": "keep"}},
		"status": map[string]any{"kubernetesStatus": map[string]any{"namespace": ns, "pvcName": claim, "pvName": "pv-short"}}}
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects,
		objects: map[string][]map[string]any{base + "volumes": {candidate}}}
	ctrl := newController(t, api, &fakePolicy{})
	ctrl.LonghornNamespace = "longhorn-system"
	if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
		t.Fatal(err)
	}
	if api.applied(base+"volumes/"+short) == nil {
		t.Fatalf("shortened volume was not labelled: applies=%v", func() []string {
			var k []string
			for x := range api.applies {
				k = append(k, x)
			}
			return k
		}())
	}
	body := api.applied("/api/v1/namespaces/" + ns + "/persistentvolumeclaims/" + claim)
	labels := nestedMap(nestedMap(body, "metadata"), "labels")
	if len(labels) != 1 || labels["recurring-job.longhorn.io/source"] != nil {
		t.Fatalf("PVC merge patch must carry only the new group: %v", labels)
	}
	if _, ok := body["spec"]; ok {
		t.Fatal("PVC patch carried spec")
	}
}

func TestR45DisabledManualAndFrequency(t *testing.T) {
	u, objects := r45User("44444444-4444-4444-8444-444444444444", "coder-u-four", "home-four", "vol-four")
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
	ctrl := newController(t, api, &fakePolicy{})
	ctrl.LonghornNamespace = "longhorn-system"
	for _, freq := range []string{"daily", "weekly"} {
		u.Home.BackupEnabled = true
		u.Home.BackupFrequency = freq
		if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
			t.Fatal(err)
		}
	}
	u.Home.BackupEnabled = false
	if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
		t.Fatal(err)
	}
}

func TestR45FrequencyUpdateDuplicateAndManual(t *testing.T) {
	u, objects := r45User("55555555-5555-4555-8555-555555555555", "coder-u-five", "home-five", "vol-five")
	u.Home.BackupEnabled, u.Home.BackupFrequency = true, "daily"
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
	ctrl := newController(t, api, &fakePolicy{})
	ctrl.LonghornNamespace = "longhorn-system"
	if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
		t.Fatal(err)
	}
	if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
		t.Fatal(err)
	}
	jobPath := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/recurringjobs/lab-home-55555555555545558555555555555555"
	job := api.applied(jobPath)
	if job == nil {
		t.Fatal("job missing")
	}
	if nestedMap(job, "spec")["cron"] != "0 0 * * *" {
		t.Fatalf("daily cron=%v", nestedMap(job, "spec")["cron"])
	}
	u.Home.BackupFrequency = "weekly"
	if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
		t.Fatal(err)
	}
	if nestedMap(api.applied(jobPath), "spec")["cron"] != "0 0 * * 0" {
		t.Fatal("weekly cron not applied")
	}
	u.Home.BackupEnabled = false
	if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
		t.Fatal(err)
	}
}

func TestR45RejectsWrongOwnerClaimRefCSIAndVolumeOwner(t *testing.T) {
	cases := map[string]func(string, map[string]map[string]any){
		"pvc-owner": func(claim string, o map[string]map[string]any) {
			nestedMap(o["/api/v1/namespaces/coder-u-bad/persistentvolumeclaims/"+claim], "metadata")["labels"].(map[string]any)[project.OwnerIDLabel] = "someone-else"
		},
		"claimref": func(claim string, o map[string]map[string]any) {
			nestedMap(nestedMap(o["pv/pv-vol-bad"], "spec"), "claimRef")["uid"] = "other-uid"
		},
		"csi": func(claim string, o map[string]map[string]any) {
			nestedMap(nestedMap(o["pv/pv-vol-bad"], "spec"), "csi")["driver"] = "other.csi"
		},
		"volume-owner": func(claim string, o map[string]map[string]any) {
			nestedMap(nestedMap(o["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-bad"], "metadata"), "labels")[project.OwnerIDLabel] = "someone-else"
		},
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			u, objects := r45User("66666666-6666-4666-8666-666666666666", "coder-u-bad", "home-bad", "vol-bad")
			u.Home.BackupEnabled, u.Home.BackupFrequency = true, "daily"
			mutate("home-bad", objects)
			api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
			ctrl := newController(t, api, &fakePolicy{})
			ctrl.LonghornNamespace = "longhorn-system"
			if err := ctrl.syncHomeRecurringJob(context.Background(), u); err == nil {
				t.Fatal("invalid Home volume accepted")
			}
			for p := range api.applies {
				if strings.Contains(p, "recurringjobs/") {
					t.Fatalf("job created for invalid volume: %s", p)
				}
			}
		})
	}
}

func TestR45SameOwnerOldVolumeIsNotSelectedAfterRebind(t *testing.T) {
	id := "77777777-7777-4777-8777-777777777777"
	ns := "coder-u-seven"
	claim := "home-seven"
	u, _ := r45User(id, ns, claim, "vol-current-long")
	u.Home.BackupEnabled, u.Home.BackupFrequency = true, "daily"
	base := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/"
	old := map[string]any{"metadata": map[string]any{"name": "vol-current", "uid": "old-volume"},
		"status": map[string]any{"kubernetesStatus": map[string]any{"namespace": ns, "pvcName": "old-claim", "pvName": "old-pv"}}}
	objects := map[string]map[string]any{
		"/api/v1/namespaces/" + ns + "/persistentvolumeclaims/" + claim: {"metadata": map[string]any{"name": claim, "uid": "pvc-new", "labels": map[string]any{project.OwnerIDLabel: id}}, "spec": map[string]any{"volumeName": "pv-new"}, "status": map[string]any{"phase": "Bound"}},
		"pv/pv-new": {"spec": map[string]any{"claimRef": map[string]any{"name": claim, "uid": "pvc-new"}, "csi": map[string]any{"driver": "driver.longhorn.io", "volumeHandle": "vol-current-long"}}},
	}
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects,
		objects: map[string][]map[string]any{base + "volumes": {old}}}
	ctrl := newController(t, api, &fakePolicy{})
	ctrl.LonghornNamespace = "longhorn-system"
	if err := ctrl.syncHomeRecurringJob(context.Background(), u); err == nil {
		t.Fatal("old volume accepted after rebind")
	}
	if len(api.applies) != 0 {
		t.Fatalf("wrote for old volume: %v", api.applies)
	}
}

func TestR45LabelPatchIsFieldLimitedAndVersioned(t *testing.T) {
	u, objects := r45User("88888888-8888-4888-8888-888888888888", "coder-u-eight", "home-eight", "vol-eight")
	u.Home.BackupEnabled, u.Home.BackupFrequency = true, "daily"
	// Attach UID/resourceVersion to volume.
	objects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-eight"]["metadata"].(map[string]any)["resourceVersion"] = "rv-1"
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
	ctrl := newController(t, api, &fakePolicy{})
	ctrl.LonghornNamespace = "longhorn-system"
	if err := ctrl.syncHomeRecurringJob(context.Background(), u); err != nil {
		t.Fatal(err)
	}
	body := api.applied("/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-eight")
	if body == nil {
		t.Fatal("no volume label write")
	}
	if _, ok := body["spec"]; ok {
		t.Fatal("label write carried spec")
	}
	if _, ok := body["status"]; ok {
		t.Fatal("label write carried status")
	}
	meta := nestedMap(body, "metadata")
	if meta["uid"] == nil || meta["resourceVersion"] == nil {
		t.Fatalf("label write lacks UID/resourceVersion: %v", meta)
	}
}
