package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func TestR34TActivePodsHTTPExact(t *testing.T) {
	e := newEnv(t)
	ctx := context.Background()
	u := uuid.New()
	if _, err := e.st.EnsureSubject(ctx, u, "r34th", ""); err != nil {
		t.Fatal(err)
	}
	readyHome(t, e.st, u)
	ws, tpl := uuid.New(), uuid.New()
	if err := e.st.MapTemplate(ctx, tpl, model.PoolCPU); err != nil {
		t.Fatal(err)
	}
	res, d, err := e.st.Admit(ctx, store.AdmitInput{SubjectID: u, WorkspaceID: ws, TemplateID: tpl,
		TemplateVersionID: uuid.New(), Transition: "create", Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30},
		BuildIntentID: uuid.New(), BuildID: uuid.New(), Now: e.now})
	if err != nil || !d.Allow {
		t.Fatalf("admit: %+v %v", d, err)
	}
	if _, err := e.st.RegisterBindingRevision(ctx, model.WorkspaceBinding{WorkspaceID: ws, CoderUserID: u,
		TemplateID: tpl, TemplateVersionID: uuid.New(), Namespace: model.NamespaceFor(u), Pool: model.PoolCPU,
		Spec: model.Spec{CPUMillicores: 1000, MemoryBytes: 1 << 30}, ReservationID: res.ID,
		BuildID: res.BuildID, RegisteredAt: e.now}); err != nil {
		t.Fatal(err)
	}
	now := e.now.Add(time.Second)
	if _, _, _, err := e.st.RecordObservations(ctx, []store.Observation{{WorkspaceID: ws, CoderUserID: u,
		Namespace: model.NamespaceFor(u), BuildID: *res.BuildID, ReservationID: res.ID,
		SpecRevision: res.SpecRevision, Kind: "pod", Name: "ws-1", ObjectUID: "uid-1", State: "running",
		CPU: 1000, Memory: 1 << 30, Source: "test", ObservedAt: now, ScanID: uuid.New(), ListComplete: true}}); err != nil {
		t.Fatal(err)
	}
	q := "/internal/v1/workspaces/" + ws.String() + "/active-pods?owner_id=" + u.String() +
		"&namespace=" + model.NamespaceFor(u) + "&build_id=" + res.BuildID.String() +
		"&reservation_id=" + res.ID.String() + "&spec_revision=1"
	code, body := e.serviceDo(t, "GET", q, runtimeToken, nil)
	if code != http.StatusOK {
		t.Fatalf("active pods: %d %s", code, body)
	}
	var out struct {
		PodUIDs []string `json:"pod_uids"`
		Pods    []struct {
			UID string `json:"uid"`
		} `json:"pods"`
	}
	if err := json.Unmarshal(body, &out); err != nil {
		t.Fatal(err)
	}
	if len(out.PodUIDs) != 1 || out.PodUIDs[0] != "uid-1" || len(out.Pods) != 1 {
		t.Fatalf("pods: %s", body)
	}
	bad := "/internal/v1/workspaces/" + ws.String() + "/active-pods?owner_id=" + u.String() +
		"&namespace=" + model.NamespaceFor(u) + "&build_id=" + uuid.NewString() +
		"&reservation_id=" + res.ID.String() + "&spec_revision=1"
	if code, _ := e.serviceDo(t, "GET", bad, runtimeToken, nil); code != http.StatusNotFound {
		t.Fatalf("wrong build = %d", code)
	}
}
