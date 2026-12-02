package httpapi_test

import (
 "context"
 "encoding/json"
 "os"
 "testing"
 "time"

 "github.com/google/uuid"
 "lab.internal/lab-policy/internal/model"
 "lab.internal/lab-policy/internal/store"
)

func TestW3R33ActualGPUDecision(t *testing.T) {
 e := newEnv(t)
 ctx := context.Background()
 u := uuid.New()
 if _, err := e.st.EnsureSubject(ctx, u, "w3-gpu", ""); err != nil { t.Fatal(err) }
 readyHome(t, e.st, u)
 if err := e.st.UpsertNamespaceStatus(ctx, model.NamespaceStatusRow{CoderUserID: u, Namespace: model.NamespaceFor(u), Ready: true, Applied: 1, Revision: 1}, e.now); err != nil { t.Fatal(err) }
 tpl := uuid.New()
 if err := e.st.MapTemplate(ctx, tpl, model.PoolGPUStandard); err != nil { t.Fatal(err) }
 if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=1 WHERE coder_user_id=$1`, u); err != nil { t.Fatal(err) }
 if _, err := e.st.Pool().Exec(ctx, "UPDATE gpu_types SET total=4,available=4,capacity_known=true,schedulable=true,observed_at=\x27"+e.now.Format(time.RFC3339)+"\x27 WHERE type_id=\x27test-t4-16gb\x27"); err != nil { t.Fatal(err) }
 admin := uuid.New()
 if err := e.st.BootstrapAdmin(ctx, admin, "w3-admin"); err != nil { t.Fatal(err) }
 spec := model.Spec{CPUMillicores: 1000, MemoryBytes: 2 << 30, GPUStandard: 1, GPUTypeID: "test-t4-16gb"}
 req, _, err := e.st.CreateRequest(ctx, store.CreateRequestInput{SubjectID: u, Pool: model.PoolGPUStandard, Spec: spec, DurationSeconds: 3600, Reason: "w3 actual gpu", Now: e.now})
 if err != nil { t.Fatal(err) }
 if _, _, err := e.st.ApproveRequest(ctx, store.ApproveInput{RequestID: req.ID, ActorID: admin, ValidFrom: e.now, ValidUntil: e.now.Add(time.Hour), Reason: "ok", Now: e.now}); err != nil { t.Fatal(err) }
 ws, intent, build := uuid.New(), uuid.New(), uuid.New()
 res, d, err := e.st.Admit(ctx, store.AdmitInput{SubjectID: u, WorkspaceID: ws, TemplateID: tpl, TemplateVersionID: uuid.New(), Transition: "create", Spec: spec, BuildIntentID: intent, BuildID: build, Now: e.now})
 if err != nil || !d.Allow { t.Fatalf("admit: %v %+v", err, d) }
 if _, err := e.st.CommitReservation(ctx, res.ID, build, ws, e.now); err != nil { t.Fatal(err) }
 b := model.WorkspaceBinding{WorkspaceID: ws, CoderUserID: u, TemplateID: tpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolGPUStandard, Spec: spec, ReservationID: res.ID, BuildID: &build, RegisteredAt: e.now, HomeClaim: model.HomeClaim(u), GPUNodeSelector: map[string]string{"lab.example/gpu-model": "Tesla-T4"}, GPUVisibleMemoryBytes: 16106127360, GPUNominalMemoryBytes: 17179869184, GPUWholeCard: true, GPUMixedCardNode: false}
 if _, err := e.st.RegisterBindingRevision(ctx, b); err != nil { t.Fatal(err) }
 body := map[string]any{"api_version": "lab.internal/v1", "kind": "AdmissionDecisionRequest",
  "subject": map[string]any{"user_id": u, "namespace": model.NamespaceFor(u), "workspace_id": ws, "build_id": build, "reservation_id": res.ID, "spec_revision": 1},
  "request": map[string]any{"uid": "w3", "operation": "CREATE", "kind": "Deployment", "name": "ws", "pool": "gpu-standard", "cpu_millicores": 1000, "memory_bytes": 2 << 30, "ephemeral_storage_bytes": 0, "gpu_count": 1, "containers": 1, "init_containers": 0}}
 code, raw := e.serviceDo(t, "POST", "/internal/v1/admission/decide", runtimeToken, body)
 if code != 200 { t.Fatalf("decide: %d %s", code, raw) }
 var dec map[string]any
 if err := json.Unmarshal(raw, &dec); err != nil { t.Fatal(err) }
 if dec["allow"] != true { t.Fatalf("actual decision denied: %s", raw) }
 if out := os.Getenv("R33_ACTUAL_DECISION"); out != "" { if err := os.WriteFile(out, raw, 0600); err != nil { t.Fatal(err) } }
}
