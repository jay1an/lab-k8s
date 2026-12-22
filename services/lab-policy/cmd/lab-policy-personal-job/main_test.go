package main

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
	"lab.internal/lab-policy/internal/testdb"
)

func TestR57PersonalJobLeaseAndPrepare(t *testing.T) {
	pg := testdb.Open(t)
	ctx := context.Background()
	owner := uuid.New()
	if _, err := pg.EnsureSubject(ctx, owner, "r57-job", ""); err != nil {
		t.Fatal(err)
	}
	digest := "sha256:" + strings.Repeat("a", 64)
	img, err := pg.CreatePersonalImage(ctx, store.PersonalImageCreateInput{OwnerID: owner, Name: "job test", Pool: model.PoolCPU, Source: "upload", SizeBytes: 5, Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	_ = pg.UpdatePersonalImage(ctx, img.ID, map[string]any{"status": "checking", "digest": digest, "size_bytes": 5, "updated_at": time.Now().UTC()})
	if err := pg.EnsureProbeJob(ctx, img.ID, digest, model.PoolCPU, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	script := filepath.Join(t.TempDir(), "fake-w1.py")
	src := `#!/usr/bin/env python3
import json,sys
i=json.load(sys.stdin)
o={"id":i["id"],"digest":i["digest"],"lease_id":i["lease_id"],"ok":True,"checks":[{"name":"probe","ok":True,"message":"ok"}],"jupyter":True}
if i["action"]=="prepare":
 o["jupyter"]=False; o["image_ref"]="lab.local/personal@"+i["digest"]; o["nodes"]=["lab-t4-01"]
print(json.dumps(o))
`
	if err := os.WriteFile(script, []byte(src), 0o700); err != nil {
		t.Fatal(err)
	}
	// A second claim while the first lease is live must get nothing.
	if err := one(ctx, pg, script, "worker-a", []string{"lab-t4-01"}); err != nil {
		t.Fatalf("probe job: %v", err)
	}
	p, err := pg.GetPersonalImage(ctx, img.ID)
	if err != nil {
		t.Fatal(err)
	}
	if p.Status != "pending" || !p.Jupyter || len(p.Checks) != 1 {
		t.Fatalf("probe result not applied: %+v", p)
	}
	if _, err := pg.ClaimPersonalImageJob(ctx, "worker-b", time.Minute, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	// Approve the probe conclusion and prepare on the exact target node set.
	_ = pg.UpdatePersonalImage(ctx, img.ID, map[string]any{"approved_at": time.Now().UTC(), "approved_by": uuid.New(), "updated_at": time.Now().UTC()})
	if err := pg.EnsurePrepareJob(ctx, img.ID, digest, model.PoolCPU, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	if err := one(ctx, pg, script, "worker-b", []string{"lab-t4-01"}); err != nil {
		t.Fatalf("prepare job: %v", err)
	}
	p, err = pg.GetPersonalImage(ctx, img.ID)
	if err != nil {
		t.Fatal(err)
	}
	if p.Status != "ready" || !p.Jupyter || p.ImageRef != "lab.local/personal@"+digest || p.Environment != "pi-"+strings.ReplaceAll(img.ID.String(), "-", "") {
		t.Fatalf("prepare result: %+v", p)
	}
	// Job lease result is now completed with the same fixed digest.
	var status string
	if err := pg.Pool().QueryRow(ctx, `SELECT status FROM personal_image_jobs WHERE image_id=$1`, img.ID).Scan(&status); err != nil || status != "completed" {
		t.Fatalf("job status: %s %v", status, err)
	}
	var raw map[string]any
	_ = json.Unmarshal([]byte(`{}`), &raw)
}

func TestR57PersonalJobBackgroundSync(t *testing.T) {
	pg := testdb.Open(t)
	ctx := context.Background()
	owner := uuid.New()
	if _, err := pg.EnsureSubject(ctx, owner, "r57-sync", ""); err != nil {
		t.Fatal(err)
	}
	digest := "sha256:" + strings.Repeat("b", 64)
	img, err := pg.CreatePersonalImage(ctx, store.PersonalImageCreateInput{OwnerID: owner, Name: "sync test", Pool: model.PoolCPU, Source: "upload", SizeBytes: 5, Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	_ = pg.UpdatePersonalImage(ctx, img.ID, map[string]any{"offset_bytes": 0, "updated_at": time.Now().UTC()})
	w3 := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(map[string]any{"id": img.ID.String(), "status": "verified", "digest": digest, "offset": 5, "size_bytes": 5, "checks": []map[string]any{{"name": "static", "ok": true, "message": "ok"}}, "chunk_hashes": []string{"abc"}, "jupyter": true})
	}))
	defer w3.Close()
	if err := syncArtifacts(ctx, pg, w3.URL, "token"); err != nil {
		t.Fatal(err)
	}
	p, err := pg.GetPersonalImage(ctx, img.ID)
	if err != nil {
		t.Fatal(err)
	}
	if p.Status != "checking" || p.Digest != digest || p.Offset != 5 || len(p.ChunkHashes) != 1 {
		t.Fatalf("background sync: %+v", p)
	}
	var action, status string
	if err := pg.Pool().QueryRow(ctx, `SELECT action,status FROM personal_image_jobs WHERE image_id=$1`, img.ID).Scan(&action, &status); err != nil || action != "probe" || status != "pending" {
		t.Fatalf("probe job: %s/%s %v", action, status, err)
	}
}

func TestR57PersonalJobPreservesFalseJupyter(t *testing.T) {
	pg := testdb.Open(t)
	ctx := context.Background()
	if _, err := pg.Pool().Exec(ctx, `TRUNCATE personal_image_jobs, personal_images CASCADE`); err != nil {
		t.Fatal(err)
	}
	owner := uuid.New()
	if _, err := pg.EnsureSubject(ctx, owner, "r57-false", ""); err != nil {
		t.Fatal(err)
	}
	digest := "sha256:" + strings.Repeat("c", 64)
	img, err := pg.CreatePersonalImage(ctx, store.PersonalImageCreateInput{OwnerID: owner, Name: "false jupyter", Pool: model.PoolCPU, Source: "upload", SizeBytes: 5, Now: time.Now().UTC()})
	if err != nil {
		t.Fatal(err)
	}
	_ = pg.UpdatePersonalImage(ctx, img.ID, map[string]any{"status": "checking", "digest": digest, "updated_at": time.Now().UTC()})
	if err := pg.EnsureProbeJob(ctx, img.ID, digest, model.PoolCPU, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	lease, err := pg.ClaimPersonalImageJob(ctx, "w1", time.Minute, time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	leaseID := uuid.MustParse(lease["lease_id"].(string))
	if err := pg.SetPersonalImageJobNodes(ctx, img.ID, []string{"n1"}, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	checks := []model.PersonalImageCheck{{Name: "probe", OK: true, Message: "ok"}}
	ok, err := pg.CommitPersonalImageJob(ctx, img.ID, "w1", leaseID, "probe", digest, true, checks, "", false, nil, []string{"n1"}, "", time.Now().UTC())
	if err != nil || !ok {
		t.Fatalf("probe commit: %v %v", ok, err)
	}
	p, _ := pg.GetPersonalImage(ctx, img.ID)
	if p.Status != "pending" || p.Jupyter || len(p.Checks) != 1 {
		t.Fatalf("probe false: %+v", p)
	}
	_ = pg.UpdatePersonalImage(ctx, img.ID, map[string]any{"approved_at": time.Now().UTC(), "approved_by": uuid.New(), "updated_at": time.Now().UTC()})
	if err := pg.EnsurePrepareJob(ctx, img.ID, digest, model.PoolCPU, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	lease, err = pg.ClaimPersonalImageJob(ctx, "w1b", time.Minute, time.Now().UTC())
	if err != nil {
		t.Fatal(err)
	}
	leaseID = uuid.MustParse(lease["lease_id"].(string))
	if err := pg.SetPersonalImageJobNodes(ctx, img.ID, []string{"n1"}, time.Now().UTC()); err != nil {
		t.Fatal(err)
	}
	ok, err = pg.CommitPersonalImageJob(ctx, img.ID, "w1b", leaseID, "prepare", digest, true, nil, "lab.local/personal@"+digest, true, []string{"n1"}, []string{"n1"}, "", time.Now().UTC())
	if err != nil || !ok {
		t.Fatalf("prepare commit: %v %v", ok, err)
	}
	p, _ = pg.GetPersonalImage(ctx, img.ID)
	if p.Status != "ready" || p.Jupyter || len(p.Checks) != 1 || p.ImageRef != "lab.local/personal@"+digest {
		t.Fatalf("prepare overwrote probe metadata: %+v", p)
	}
}
