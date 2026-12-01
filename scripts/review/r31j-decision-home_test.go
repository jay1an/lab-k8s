package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/google/uuid"
	"io"
	"log/slog"

	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
)

// W5 R31H: exercise the real Policy Decide handler with a server-controlled
// owner->models approval, then save its constraints for the Runtime check.
func TestCoordinatorR31JRealDecisionHomeFacts(t *testing.T) {
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, nil)
	ctx := context.Background()
	owner := uuid.MustParse("585608ca-cffb-4ccd-a426-cec3c4d5dd6e")
	ws := uuid.MustParse("06363c30-4869-437a-bc36-b40b36500fe7")
	build := uuid.MustParse("99999999-9999-4999-8999-999999999999")
	reservation := uuid.MustParse("88888888-8888-4888-8888-888888888888")
	if _, err := e.st.EnsureSubject(ctx, owner, "r31-decision", ""); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.RegisterHomeIdentity(ctx, owner, 31031, 31031, "r31-coordinator", e.now); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY', hard_limit_bytes=1073741824,
		enforce='longhorn', volume_name=$2, backend_kind='longhorn',
        namespace=$3, claim=$4, uid=31031, gid=31031,
        storage_class='lab-home-longhorn', csi_driver='driver.longhorn.io', registered_at=now()
        WHERE coder_user_id=$1`, owner, "synthetic-volume", model.NamespaceFor(owner), model.HomeClaim(owner)); err != nil {
		t.Fatal(err)
	}
	if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{CoderUserID: owner,
		Namespace: model.NamespaceFor(owner), Ready: true, Applied: 3, Revision: 1}, e.now); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO reservations
		(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,
		 state,build_intent_id,created_at,expires_at) VALUES ($1,$2,$3,'cpu',4000,17179869184,0,0,0,'COMMITTED',$4,now(),now()+interval '1 hour')`,
		reservation, owner, ws, uuid.New()); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO workspace_bindings
		(workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,
		 memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,build_id,registered_at,spec_revision)
		VALUES ($1,$2,$3,$4,$5,'cpu',4000,17179869184,0,0,0,$6,$7,now(),1)`,
		ws, owner, uuid.New(), uuid.New(), model.NamespaceFor(owner), reservation, build); err != nil {
		t.Fatal(err)
	}
	srv := &httpapi.Server{Store: e.st, Coder: e.coder,
		Tokens: map[string]string{"runtime": "runtime"}, PublicVolumeClaims: map[uuid.UUID][]string{owner: {"models"}},
		Logger: slog.New(slog.NewTextHandler(io.Discard, nil)), Now: func() time.Time { return e.now }}
	ts := httptest.NewServer(srv.InternalHandler())
	defer ts.Close()
	body, _ := json.Marshal(map[string]any{
		"api_version": "lab.internal/v1", "kind": "AdmissionRequest",
		"subject": map[string]any{"user_id": owner, "namespace": model.NamespaceFor(owner), "workspace_id": ws,
			"build_id": build, "reservation_id": reservation, "spec_revision": 1},
		"request": map[string]any{"uid": "w5-r31", "operation": "CREATE", "kind": "Pod", "name": "w5-r31",
			"pool": "cpu", "cpu_millicores": 4000, "memory_bytes": 17179869184, "ephemeral_storage_bytes": 0, "gpu_count": 0},
	})
	req, _ := http.NewRequest(http.MethodPost, ts.URL+"/internal/v1/admission/decide", bytes.NewReader(body))
	req.Header.Set("Authorization", "Bearer runtime")
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != 200 {
		t.Fatalf("decide %d: %s", resp.StatusCode, raw)
	}
	var out struct {
		Allow       bool `json:"allow"`
		Constraints struct {
			PublicVolumeClaims []string `json:"public_volume_claims"`
		} `json:"constraints"`
	}
	if err := json.Unmarshal(raw, &out); err != nil {
		t.Fatal(err)
	}
	if !out.Allow || len(out.Constraints.PublicVolumeClaims) != 1 || out.Constraints.PublicVolumeClaims[0] != "models" {
		t.Fatalf("decision did not carry server-approved public claim: %s", raw)
	}
	if err := os.WriteFile(filepath.Join(os.Getenv("R31_OUTPUT"), "actual-home-decision.json"), raw, 0600); err != nil {
		t.Fatal(err)
	}
	var facts struct {
		Constraints struct {
			HomeClaim string `json:"home_claim"`
			HomeUID   int64  `json:"home_uid"`
			HomeGID   int64  `json:"home_gid"`
			HomeClass string `json:"home_class"`
		} `json:"constraints"`
	}
	if err := json.Unmarshal(raw, &facts); err != nil {
		t.Fatal(err)
	}
	if facts.Constraints.HomeClaim != model.HomeClaim(owner) || facts.Constraints.HomeUID != 31031 ||
		facts.Constraints.HomeGID != 31031 || facts.Constraints.HomeClass != "lab-home-longhorn" {
		t.Errorf("real registered Home facts absent from admission decision: %s", raw)
	}
	for _, tc := range []struct {
		name, update string
		allow        bool
	}{
		{"missing-uid-denied", "uid=NULL", false},
		{"registered-identity-conflict-denied", "uid=31032,gid=31032", false},
		{"longhorn-missing-class-denied", "storage_class=''", false},
		{"legacy-nfs-empty-class-allowed", "backend_kind='nfs',storage_class='',csi_driver='',claim=''", true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			// Restore this test's own synthetic Home before each isolated boundary.
			if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET uid=31031,gid=31031,
				backend_kind='longhorn',storage_class='lab-home-longhorn',csi_driver='driver.longhorn.io',claim=$2
				WHERE coder_user_id=$1`, owner, model.HomeClaim(owner)); err != nil {
				t.Fatal(err)
			}
			if _, err := e.st.Pool().Exec(ctx, "UPDATE homes SET "+tc.update+" WHERE coder_user_id=$1", owner); err != nil {
				t.Fatal(err)
			}
			req, _ := http.NewRequest(http.MethodPost, ts.URL+"/internal/v1/admission/decide", bytes.NewReader(body))
			req.Header.Set("Authorization", "Bearer runtime")
			resp, err := http.DefaultClient.Do(req)
			if err != nil {
				t.Fatal(err)
			}
			defer resp.Body.Close()
			raw, err := io.ReadAll(resp.Body)
			if err != nil {
				t.Fatal(err)
			}
			var decision struct {
				Allow bool `json:"allow"`
			}
			if err := json.Unmarshal(raw, &decision); err != nil {
				t.Fatal(err)
			}
			if resp.StatusCode != 200 || decision.Allow != tc.allow {
				t.Errorf("Home registration boundary: status=%d want_allow=%t body=%s", resp.StatusCode, tc.allow, raw)
			}
		})
	}

}
