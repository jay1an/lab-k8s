package httpapi_test

import (
	"encoding/json"
	"net/http"
	"testing"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

// Exercise the same two reports as Runtime. An admission response alone
// must not give tests a way to charge or refund a workspace.
func (e *env) reportPod(t *testing.T, id uuid.UUID, state string) {
	t.Helper()
	r, err := e.st.GetReservation(t.Context(), id)
	if err != nil || r.BuildID == nil {
		t.Fatal("missing reservation", err)
	}
	o := store.Observation{
		WorkspaceID: r.WorkspaceID, CoderUserID: r.SubjectID, Namespace: model.NamespaceFor(r.SubjectID),
		ReservationID: id, BuildID: *r.BuildID, SpecRevision: r.SpecRevision,
		Kind: "pod", Name: "pod-" + id.String(), ObjectUID: uuid.NewString(), State: state,
		CPU: r.Spec.CPUMillicores, Memory: r.Spec.MemoryBytes, Source: "kubernetes",
		ScanID: uuid.New(), ListComplete: true, ObservedAt: e.now,
	}
	code, body := e.serviceDo(t, http.MethodPost, "/internal/v1/runtime/observations", runtimeToken,
		map[string]any{"observations": []store.Observation{o}})
	var ack struct {
		Accepted int `json:"accepted"`
	}
	if code != http.StatusAccepted || json.Unmarshal(body, &ack) != nil || ack.Accepted != 1 {
		t.Fatalf("report %s: %d %s", state, code, body)
	}
	if state != "missing" {
		return
	}
	code, body = e.serviceDo(t, http.MethodPost, "/internal/v1/workspaces/"+o.WorkspaceID.String()+"/released", runtimeToken,
		store.ReleasedRequest{WorkspaceID: o.WorkspaceID, CoderUserID: o.CoderUserID, Namespace: o.Namespace, ReservationID: id,
			BuildID: o.BuildID, SpecRevision: o.SpecRevision, ObjectUID: o.ObjectUID, ScanID: o.ScanID, ObservedAt: o.ObservedAt, Reason: model.ReleaseClientCancelled})
	var result struct {
		Released bool `json:"released"`
	}
	if code != http.StatusOK || json.Unmarshal(body, &result) != nil || !result.Released {
		t.Fatalf("release: %d %s", code, body)
	}
}
