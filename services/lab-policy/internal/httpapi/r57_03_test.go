package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR57JobsRouteInternalOnlyAndRole(t *testing.T) {
	e := newEnv(t)
	e.srv.PersonalImagesEnabled = true
	owner := uuid.New()
	if _, err := e.st.EnsureSubject(context.Background(), owner, "r57-job-route", ""); err != nil {
		t.Fatal(err)
	}
	img, err := e.st.CreatePersonalImage(context.Background(), store.PersonalImageCreateInput{OwnerID: owner, Name: "route", Pool: "cpu", Source: "upload", SizeBytes: 5, Now: e.now})
	if err != nil {
		t.Fatal(err)
	}
	digest := "sha256:" + strings.Repeat("a", 64)
	if _, err := e.st.RecordArtifact(context.Background(), img, artifact.Receipt{
		ID: img.ID, Status: "verified", SizeBytes: 5, Offset: 5, Digest: digest, Jupyter: true, Checks: []model.PersonalImageCheck{{Name: "static", OK: true}}}, e.now); err != nil {
		t.Fatal(err)
	}
	lease, err := e.st.ClaimPersonalImageJob(context.Background(), "w1", []string{"n1"}, time.Minute, e.now)
	if err != nil || lease == nil {
		t.Fatalf("lease: %v %v", lease, err)
	}
	leaseID := lease.LeaseID.String()
	token := "q0123456789abcdef01234567"
	e.srv.Tokens[token] = "personal-image-w1"
	member := e.login(t, coder.User{ID: uuid.New(), Username: "r57-member", Status: "active"})
	path := "/internal/r57/jobs/" + img.ID.String() + "?action=probe&digest=" + digest + "&lease_id=" + leaseID
	// The same path must not be exposed on the public listener.
	if code, _ := e.do(t, e.public.URL+path, http.MethodGet, member, token, nil); code == http.StatusOK {
		t.Fatal("job route served on public listener")
	}
	// A provisioner token (even if valid) cannot read a personal-image lease.
	if code, raw := e.serviceDo(t, http.MethodGet, path, provisionerToken, nil); code == http.StatusOK {
		t.Fatalf("provisioner read lease: %d %s", code, raw)
	}
	code, raw := e.serviceDo(t, http.MethodGet, path, token, nil)
	if code != http.StatusOK {
		t.Fatalf("personal-image-w1 read lease: %d %s", code, raw)
	}
	var got struct {
		ID      string `json:"id"`
		Action  string `json:"action"`
		Digest  string `json:"digest"`
		Pool    string `json:"pool"`
		LeaseID string `json:"lease_id"`
		Jupyter bool   `json:"jupyter"`
	}
	if err := json.Unmarshal(raw, &got); err != nil {
		t.Fatal(err)
	}
	if got.ID != img.ID.String() || got.Action != "probe" || got.Digest != digest || got.Pool != "cpu" || got.LeaseID != leaseID || !got.Jupyter {
		t.Fatalf("lease response: %s", raw)
	}
}
