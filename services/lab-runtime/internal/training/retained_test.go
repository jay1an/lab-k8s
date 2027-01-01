package training

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

func TestRetainedTrainingVolume(t *testing.T) {
	p := plan()
	name := policy.HomeClaimFor(p.Owner)
	p.Volume = "lab-" + name + "-r34"
	if Valid(p) {
		t.Fatal("missing identity pin")
	}
	p.RetainedPin = fmt.Sprintf("%x", sha256.Sum256([]byte(testPVC+"|"+testPod+"|retained-volume")))
	if !Valid(p) {
		t.Fatal("valid retained plan")
	}
	labels := obj{Owner: p.Owner, "lab.example/r34-canonical": "true"}
	claim := obj{"metadata": obj{"uid": testPVC, "name": name, "namespace": Namespace(p), "labels": labels},
		"spec":   obj{"volumeName": p.Volume, "accessModes": []any{"ReadWriteMany"}, "storageClassName": "lab-home-longhorn"},
		"status": obj{"phase": "Bound"}}
	ref := obj{"uid": testPVC, "name": name, "namespace": Namespace(p)}
	csi := obj{"driver": "driver.longhorn.io", "volumeHandle": "retained-volume"}
	volume := obj{"metadata": obj{"uid": testPod, "name": p.Volume, "labels": labels},
		"spec":   obj{"storageClassName": "lab-home-longhorn", "claimRef": ref, "csi": csi, "persistentVolumeReclaimPolicy": "Retain", "accessModes": []any{"ReadWriteMany"}},
		"status": obj{"phase": "Bound"}}
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if strings.HasSuffix(r.URL.Path, "/persistentvolumeclaims/"+name) {
			json.NewEncoder(w).Encode(claim)
			return
		}
		if strings.HasSuffix(r.URL.Path, "/persistentvolumes/"+p.Volume) {
			json.NewEncoder(w).Encode(volume)
			return
		}
		http.NotFound(w, r)
	}))
	defer api.Close()
	client, err := kube.New(api.URL, "", nil)
	if err != nil {
		t.Fatal(err)
	}
	if err = CheckHome(t.Context(), client, p); err != nil {
		t.Fatal(err)
	}
	for _, x := range []struct {
		target obj
		key    string
	}{{ref, "uid"}, {labels, Owner}, {metadata(volume), "uid"}, {csi, "volumeHandle"}, {csi, "driver"}, {ref, "namespace"}, {metadata(claim), "uid"}} {
		prev := x.target[x.key]
		x.target[x.key] = testID
		if CheckHome(t.Context(), client, p) == nil {
			t.Fatalf("trusting changed %s", x.key)
		}
		x.target[x.key] = prev
	}
	p.Owner = testJob
	if Valid(p) {
		t.Fatal("cross-owner static volume")
	}
}
