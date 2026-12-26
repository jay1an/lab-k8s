//go:build imageintegration

package httpapi_test

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
	"time"

	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/testdb"
)

// Run only through scripts/review/r57/pipeline.py. The driver creates a
// private PostgreSQL socket, an OCI test image and a loopback ingest server.
func TestPersonalImagePipeline(t *testing.T) {
	work := os.Getenv("LAB_TEST_IMAGE_WORK")
	if work == "" || os.Getenv("LAB_POLICY_TEST_DSN") == "" {
		t.Fatal("run the isolated image pipeline")
	}
	data := readImageFixture(t, filepath.Join(work, "image.tar"))
	if len(data) <= artifact.ChunkBytes {
		t.Fatal("expected a multi-part upload")
	}
	storage := artifact.Client{URL: os.Getenv("LAB_POLICY_PERSONAL_IMAGES_W3_URL"), Token: os.Getenv("LAB_POLICY_PERSONAL_IMAGES_W3_TOKEN")}
	for _, mode := range []string{"complete", "wrong-target", "wrong-cri", "wrong-config"} {
		t.Run(mode, func(t *testing.T) {
			dir := t.TempDir()
			var workerEnv []string
			finish := func(e *env, p *model.PersonalImage, action string) {
				t.Helper()
				if action == "probe" {
					workerEnv = imageWorkerEnvironment(t, e, dir, work, mode, storage.URL)
				}
				expected := "pending"
				if action == "prepare" {
					expected = "ready"
					if mode != "complete" {
						expected = "failed"
					}
				}
				runImageWorker(t, e, work, workerEnv, p, expected)
			}
			checkImageFlow(t, imageFlow{storage: storage, data: data, finish: finish, expectPrepareFailure: mode != "complete"})
			// For each rejection prove the intended second-node fault was
			// reached, rather than accidentally accepting a setup failure.
			last := "inspected"
			if mode == "wrong-target" {
				last = "mismatch"
			}
			for _, marker := range []string{"node-a/probe-cleaned", "node-a/inspected", "node-b/" + last} {
				if _, err := os.Stat(filepath.Join(dir, marker)); err != nil {
					t.Fatalf("missing %s: %v", marker, err)
				}
			}
		})
	}
}

func readImageFixture(t *testing.T, filename string) []byte {
	t.Helper()
	raw, err := os.ReadFile(filename)
	if err != nil {
		t.Fatal(err)
	}
	return raw
}

func imageWorkerEnvironment(t *testing.T, e *env, dir, work, mode, storeURL string) []string {
	t.Helper()
	runtime := os.Getenv("LAB_TEST_IMAGE_RUNTIME")
	read, auth := filepath.Join(work, "read"), filepath.Join(work, "lease")
	e.srv.Tokens[string(readImageFixture(t, auth))] = "personal-image-w1"
	fixture := readImageFixture(t, os.Getenv("LAB_TEST_IMAGE_NODE"))
	writeConfig := func(path string, value any) {
		t.Helper()
		raw, err := json.Marshal(value)
		if err != nil {
			t.Fatal(err)
		}
		if err = os.WriteFile(path, raw, 0600); err != nil {
			t.Fatal(err)
		}
	}
	endpoints := map[string]string{}
	for _, node := range []string{"node-a", "node-b"} {
		folder := filepath.Join(dir, node)
		if err := os.Mkdir(folder, 0700); err != nil {
			t.Fatal(err)
		}
		tool := filepath.Join(folder, "node")
		if err := os.WriteFile(tool, fixture, 0700); err != nil {
			t.Fatal(err)
		}
		endpoints[node] = tool
		writeConfig(filepath.Join(folder, "config.json"), map[string]string{
			"w2_url": e.internal.URL, "w2_token_file": auth, "w3_url": storeURL, "w3_token_file": read,
			"ctr": tool, "crictl": tool, "node_name": node,
		})
	}
	mapping := filepath.Join(dir, "helpers.json")
	writeConfig(mapping, endpoints)
	return append(os.Environ(),
		"LAB_POLICY_DATABASE_URL="+testdb.DSN(e.st),
		"LAB_POLICY_PERSONAL_IMAGE_W1_COMMAND="+filepath.Join(runtime, "r57-image-job"),
		"LAB_POLICY_PERSONAL_IMAGE_JOB_ONCE=true", "LAB_POLICY_PERSONAL_IMAGE_NODES=node-a,node-b",
		"LAB_R57_ALLOWED_NODES=node-a,node-b", "LAB_R57_CASE="+mode,
		"LAB_R57_W2_URL="+e.internal.URL, "LAB_R57_W2_TOKEN_FILE="+auth,
		"LAB_R57_W3_URL="+storeURL, "LAB_R57_W3_TOKEN_FILE="+read,
		"LAB_R57_PROBE_HELPER="+filepath.Join(runtime, "r57-probe-helper"),
		"LAB_R57_PROBE_CONFIG="+filepath.Join(dir, "node-a", "config.json"),
		"LAB_R57_NODE_HELPERS="+mapping, "LAB_R57_NODE_HELPER="+filepath.Join(runtime, "r57-node-helper"))
}

func runImageWorker(t *testing.T, e *env, work string, workerEnv []string, p *model.PersonalImage, want string) {
	t.Helper()
	ctx, cancel := context.WithTimeout(t.Context(), 30*time.Second)
	defer cancel()
	for {
		cmd := exec.CommandContext(ctx, filepath.Join(work, "job"))
		cmd.Env = workerEnv
		if out, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("image worker: %v %s", err, out)
		}
		item, err := e.st.GetPersonalImage(ctx, p.ID)
		if err != nil || item == nil {
			t.Fatal("worker state missing", err)
		}
		if item.Status == want {
			if item.Digest != os.Getenv("LAB_TEST_IMAGE_DIGEST") {
				t.Fatal("worker digest differs from uploaded image")
			}
			return
		}
		if item.Status != "checking" {
			t.Fatalf("expected %s, got %s (%s)", want, item.Status, item.Reason)
		}
		// A static check can still be processing on the first worker poll.
		select {
		case <-ctx.Done():
			t.Fatal("timed out waiting for the static check")
		case <-time.After(150 * time.Millisecond):
		}
	}
}
