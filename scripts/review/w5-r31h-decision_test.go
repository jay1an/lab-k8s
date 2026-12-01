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
	"log/slog"
	"io"

	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/model"
)

// W5 R31H: exercise the real Policy Decide handler with a server-controlled
// owner->models approval, then save its constraints for the Runtime check.
func TestW5R31RealDecisionPublicClaims(t *testing.T) {
	e, _ := r5Env(t, staticResources{raw: []byte(snapshotJSON)}, nil)
	ctx := context.Background()
	owner, ws, build, reservation := uuid.New(), uuid.New(), uuid.New(), uuid.New()
	if _, err := e.st.EnsureSubject(ctx, owner, "r31-decision", ""); err != nil { t.Fatal(err) }
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET status='READY', hard_limit_bytes=1073741824,
		enforce='longhorn', volume_name=$2 WHERE coder_user_id=$1`, owner, "home-"+owner.String()); err != nil { t.Fatal(err) }
	if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{CoderUserID: owner,
		Namespace: model.NamespaceFor(owner), Ready: true, Applied: 3, Revision: 1}, e.now); err != nil { t.Fatal(err) }
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO reservations
		(id,subject_id,workspace_id,pool_id,cpu_millicores,memory_bytes,gpu_standard,gpu_premium,scratch_bytes,
		 state,build_intent_id,created_at,expires_at) VALUES ($1,$2,$3,'cpu',1000,1073741824,0,0,0,'COMMITTED',$4,now(),now()+interval '1 hour')`,
		reservation, owner, ws, uuid.New()); err != nil { t.Fatal(err) }
	if _, err := e.st.Pool().Exec(ctx, `INSERT INTO workspace_bindings
		(workspace_id,coder_user_id,template_id,template_version_id,namespace,pool_id,cpu_millicores,
		 memory_bytes,gpu_standard,gpu_premium,scratch_bytes,reservation_id,build_id,registered_at,spec_revision)
		VALUES ($1,$2,$3,$4,$5,'cpu',1000,1073741824,0,0,0,$6,$7,now(),1)`,
		ws, owner, uuid.New(), uuid.New(), model.NamespaceFor(owner), reservation, build); err != nil { t.Fatal(err) }
	srv := &httpapi.Server{Store: e.st, Coder: e.coder,
		Tokens: map[string]string{"runtime": "runtime"}, PublicVolumeClaims: map[uuid.UUID][]string{owner: {"models"}},
		Logger: slog.New(slog.NewTextHandler(io.Discard, nil)), Now: func() time.Time { return e.now }}
	ts := httptest.NewServer(srv.InternalHandler()); defer ts.Close()
	body, _ := json.Marshal(map[string]any{
		"api_version": "lab.internal/v1", "kind": "AdmissionRequest",
		"subject": map[string]any{"user_id": owner, "namespace": model.NamespaceFor(owner), "workspace_id": ws,
			"build_id": build, "reservation_id": reservation, "spec_revision": 1},
		"request": map[string]any{"uid": "w5-r31", "operation": "CREATE", "kind": "Pod", "name": "w5-r31",
			"pool": "cpu", "cpu_millicores": 1000, "memory_bytes": 1073741824, "ephemeral_storage_bytes": 0, "gpu_count": 0},
	})
	req, _ := http.NewRequest(http.MethodPost, ts.URL+"/internal/v1/admission/decide", bytes.NewReader(body))
	req.Header.Set("Authorization", "Bearer runtime")
	resp, err := http.DefaultClient.Do(req); if err != nil { t.Fatal(err) }
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	if resp.StatusCode != 200 { t.Fatalf("decide %d: %s", resp.StatusCode, raw) }
	var out struct {
		Allow bool `json:"allow"`
		Constraints struct { PublicVolumeClaims []string `json:"public_volume_claims"` } `json:"constraints"`
	}
	if err := json.Unmarshal(raw, &out); err != nil { t.Fatal(err) }
	if !out.Allow || len(out.Constraints.PublicVolumeClaims) != 1 || out.Constraints.PublicVolumeClaims[0] != "models" {
		t.Fatalf("decision did not carry server-approved public claim: %s", raw)
	}
	if err := os.WriteFile(filepath.Join(os.Getenv("R31_OUTPUT"), "actual-decision.json"), raw, 0600); err != nil { t.Fatal(err) }
}
