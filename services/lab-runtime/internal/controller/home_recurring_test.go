package controller

import (
	"context"
	"testing"
)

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
