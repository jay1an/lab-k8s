package controller

import (
	"context"
	"testing"

	"lab.example.org/lab-runtime/internal/homebackup"
	"lab.example.org/lab-runtime/internal/project"
)

func TestDailyEnrollmentDoesNotTouchExistingHomes(t *testing.T) {
	s := studentState()
	s.Users[0].ManagedStudent = false
	api := &fakeKube{applies: map[string]map[string]any{}}
	ctrl := newController(t, api, &fakePolicy{state: s})
	ctrl.ManagedStudents = true
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	disk := api.applied("/api/v1/namespaces/" + testNS + "/persistentvolumeclaims/" + s.Users[0].Home.Claim)
	labels := nestedMap(nestedMap(disk, "metadata"), "labels")
	if disk == nil || labels[project.HomeDailyLabel] != nil || labels[project.RecurringSource] != nil {
		t.Fatalf("legacy PVC ownership changed: %v", disk)
	}
}

func TestBackupErrorDoesNotBlockWorkspace(t *testing.T) {
	s := studentState()
	s.Users[0].Home.BackupEnabled = true
	s.Users[0].Home.BackupFrequency = "weekly"
	api := &fakeKube{applies: map[string]map[string]any{}}
	p := &fakePolicy{state: s}
	ctrl := newController(t, api, p)
	ctrl.ManagedStudents = true
	status, err := ctrl.Reconcile(context.Background())
	if err == nil || len(status) != 1 || !status[0].Ready || len(p.statusReports) != 1 || !p.statusReports[0].Ready {
		t.Fatalf("expected backup selection failure and ready namespace: %+v, %v", status, err)
	}
}

func TestRemovalPinnedToPersonalJob(t *testing.T) {
	path := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/recurringjobs/" + homebackup.JobNameForOwner(testUser)
	for _, mode := range []string{"missing", "other", "mine"} {
		api := &fakeKube{applies: map[string]map[string]any{}, getObjects: map[string]map[string]any{}}
		if mode != "missing" {
			owner := testUser
			if mode == "other" {
				owner = "other"
			}
			api.getObjects[path] = map[string]any{"metadata": map[string]any{"uid": "original-id",
				"labels": map[string]any{project.OwnerIDLabel: owner, "lab.example/home-backup": "true"}}}
		}
		ctrl := newController(t, api, &fakePolicy{})
		err := ctrl.removePersonalSchedule(context.Background(), testUser, "")
		removed := api.applied("DELETE " + path)
		if (mode == "other") != (err != nil) || (mode == "mine") != (removed != nil) ||
			(removed != nil && nestedMap(removed, "preconditions")["uid"] != "original-id") {
			t.Fatalf("mode %s, delete %+v, err %v", mode, removed, err)
		}
	}
}

func TestExtraSelectionPreservesSharedMembership(t *testing.T) {
	const group = "owner-binding"
	const key = "recurring-job-group.longhorn.io/" + group
	const path = "/api/v1/namespaces/owner/persistentvolumeclaims/home"
	const defaultGroup = "recurring-job-group.longhorn.io/default"
	for _, mode := range []string{"source", "daily", "custom", "repeated"} {
		api := &fakeKube{applies: map[string]map[string]any{}}
		ctrl := newController(t, api, &fakePolicy{})
		volume := map[string]any{"name": "v", "labels": map[string]any{project.HomeDailyLabel: "enabled", defaultGroup: "enabled"}}
		pvc := map[string]any{"uid": "claim-uid", "resourceVersion": "42", "labels": map[string]any{}}
		if mode == "source" || mode == "repeated" {
			pvc["labels"] = map[string]any{project.HomeDailyLabel: "enabled", project.RecurringSource: "enabled"}
		}
		if mode == "custom" {
			nestedMap(volume, "labels")["recurring-job.longhorn.io/custom"] = "enabled"
		}
		if mode == "repeated" {
			nestedMap(pvc, "labels")[key] = "enabled"
		}
		err := ctrl.selectHomeSchedule(context.Background(), "owner", "home", pvc, volume, group)
		if (err != nil) != (mode == "custom") {
			t.Fatalf("mode %s: %v", mode, err)
		}
		if mode == "custom" || mode == "repeated" {
			if len(api.applies) != 0 {
				t.Fatal("unexpected write")
			}
			continue
		}
		m := nestedMap(api.applied(path), "metadata")
		labels := nestedMap(m, "labels")
		if m["uid"] != "claim-uid" || m["resourceVersion"] != "42" || labels[key] != "enabled" || len(api.applies) != 1 {
			t.Fatalf("unexpected selection patch %+v", api.applies)
		}
		if mode == "daily" && (labels[project.HomeDailyLabel] != "enabled" || labels[project.RecurringSource] != "enabled" || labels[defaultGroup] != "enabled") {
			t.Fatal("lost group on previous Home")
		}
	}
}

func TestHomeRecurringJobFollowsSettings(t *testing.T) {
	s := homeTaskState()
	s.Users[0].Home.BackupEnabled = true
	s.Users[0].Home.BackupFrequency = "daily"
	objects := homeTaskObjects(testUser, 1<<30, "Bound")
	objects["/apis/longhorn.io/v1beta2/namespaces/longhorn-system/volumes/vol-home"] = map[string]any{
		"metadata": map[string]any{"name": "vol-home", "uid": "volume-uid", "labels": map[string]any{"recurring-job-group.longhorn.io/default": "enabled"}},
		"spec":     map[string]any{"backupTargetName": "nas-main"},
	}
	api := &fakeKube{applies: map[string]map[string]any{}, getObjects: objects}
	p := &fakePolicy{state: s}
	ctrl := newController(t, api, p)
	ctrl.LonghornNamespace = "longhorn-system"
	if _, err := ctrl.Reconcile(context.Background()); err != nil {
		t.Fatal(err)
	}
	path := "/apis/longhorn.io/v1beta2/namespaces/longhorn-system/recurringjobs/lab-home-11111111111141118111111111111111"
	if api.applied(path) == nil {
		t.Fatal("enabled automatic backup did not create the standard RecurringJob")
	}
}
