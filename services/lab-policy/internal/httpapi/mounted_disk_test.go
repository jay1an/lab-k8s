package httpapi

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestMountedDiskBindingAndAge(t *testing.T) {
	now := time.Unix(1800000000, 0).UTC()
	owner := uuid.MustParse("11111111-1111-4111-8111-111111111111")
	h := model.Home{CoderUserID: owner, Status: model.HomeReady, Namespace: model.NamespaceFor(owner), Claim: model.HomeClaim(owner),
		InitializedClaimUID: "22222222-2222-4222-8222-222222222222", VolumeName: "static-home", BackendKind: "longhorn",
		StorageClass: "lab-home-longhorn", CSIDriver: "driver.longhorn.io"}
	// Same synthetic volume digest as scripts/review/r71/test_mounted.py.
	const expectedBinding = "06deb1bbca940434e4fc8e58b4b98f1c17afb4e56cf93f822974924bd635d477"
	uid := uuid.New().String()
	r := store.ExchangeRecord{ExchangeBinding: store.ExchangeBinding{CoderUUID: owner, StorageID: strings.Repeat("a", 32), Enabled: true, Generation: 1},
		IdentityActive: true, GroupPresent: true, Phase: "ready", Namespace: h.Namespace, Claim: "exchange-" + strings.Repeat("a", 32), PVCUID: uid, VolumeHandle: "pvc-" + uid}
	exchange := diskKey("exchange", r.Namespace, r.Claim, r.PVCUID, r.VolumeHandle)
	file := filepath.Join(t.TempDir(), "samples.json")
	write := func(change string, value any) {
		t.Helper()
		home := map[string]any{"total": 100, "used": 70, "available": 25, "files": 1000, "free_files": 4, "at": now.Unix()}
		if change != "" {
			home[change] = value
		}
		rows := map[string]any{expectedBinding: home, exchange: map[string]any{"total": 50, "used": 8, "available": 30, "files": 500, "free_files": 400, "at": now.Unix()}}
		b, err := json.Marshal(map[string]any{"version": 1, "at": now.Unix(), "volumes": rows})
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(file, b, 0600); err != nil {
			t.Fatal(err)
		}
	}
	write("", nil)
	// A fresh mounted reading avoids any call to Coder or the metadata cache.
	reader := &diskReader{}
	s := Server{diskSamplesPath: file, Workspaces: reader, Now: func() time.Time { return now }}
	got := s.homeDiskUsage(t.Context(), owner, &h)
	if got == nil || got.Status != "fresh" || got.Source != "kubelet" || *got.UsedBytes != 70 || *got.FreeFiles != 4 || reader.lists != 0 {
		t.Fatal(got)
	}
	public, _ := json.Marshal(got)
	for _, private := range []string{owner.String(), h.Claim, h.VolumeName, h.InitializedClaimUID, expectedBinding} {
		if strings.Contains(string(public), private) {
			t.Fatal("private binding escaped")
		}
	}
	if g := exchangeReading(file, &r, owner, now); g == nil || *g.UsedBytes != 8 || *g.FreeFiles != 400 {
		t.Fatal(g)
	}
	if homeReading(file, &h, uuid.New(), now) != nil || exchangeReading(file, &r, uuid.New(), now) != nil {
		t.Fatal("foreign sample")
	}
	for _, edit := range []func(*model.Home){
		func(x *model.Home) { x.InitializedClaimUID = uuid.New().String() },
		func(x *model.Home) { x.Namespace = "foreign" },
		func(x *model.Home) { x.VolumeName = "replacement" },
		func(x *model.Home) { x.Claim = "another" },
		func(x *model.Home) { x.Status = "PROVISIONING" },
	} {
		other := h
		edit(&other)
		if homeReading(file, &other, owner, now) != nil {
			t.Fatal("mismatched sample")
		}
	}
	r.ManualRevoked = true
	if exchangeReading(file, &r, owner, now) != nil {
		t.Fatal("revoked")
	}
	r.ManualRevoked = false
	r.PVCUID = uuid.New().String()
	r.VolumeHandle = "pvc-" + r.PVCUID
	if exchangeReading(file, &r, owner, now) != nil {
		t.Fatal("replacement")
	}
	stale := homeReading(file, &h, owner, now.Add(181*time.Second))
	if stale == nil || stale.Status != "stale" || *stale.ObservedAt != now.Format(time.RFC3339) {
		t.Fatal(stale)
	}
	if preferRecent(stale, &store.HomeDiskObservation{ObservedAt: now.Add(time.Minute)}, now.Add(181*time.Second)).Source != "coder_agent" {
		t.Fatal("newer agent reading hidden")
	}
	if homeReading(file, &h, owner, now.Add(8*24*time.Hour)) != nil || homeReading(file, &h, owner, now.Add(-time.Second)) != nil {
		t.Fatal("expired or future sample")
	}
	for field, value := range map[string]any{"files": nil, "total": 0, "used": 76, "available": -1, "free_files": 1001, "at": now.Unix() + 1} {
		write(field, value)
		if homeReading(file, &h, owner, now) != nil {
			t.Fatal(field)
		}
	}
}
