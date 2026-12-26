package httpapi_test

import (
	"bytes"
	"context"
	"encoding/json"
	"github.com/google/uuid"
	"io"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"net/http"
	"testing"
)

func TestTrainingHTTP(t *testing.T) {
	e := newEnv(t)
	owner, other := uuid.New(), uuid.New()
	token := e.login(t, coder.User{ID: owner, Username: "r58-owner", Status: "active"})
	second := e.login(t, coder.User{ID: other, Username: "r58-other", Status: "active"})
	jobs := "/api/v2/lab/platform/training/jobs"
	if status, _ := e.userDo(t, "GET", jobs, token, nil); status != 404 {
		t.Fatalf("disabled %d", status)
	}
	e.srv.TrainingOwners = map[uuid.UUID]bool{owner: true, other: true}
	if status, _ := e.userDo(t, "GET", jobs, token, nil); status != 200 {
		t.Fatal(status)
	}
	if status, _ := e.userDo(t, "GET", jobs+"?cursor=incomplete", token, nil); status != 400 {
		t.Fatalf("bad cursor status %d", status)
	}
	readyHome(t, e.st, owner)
	ctx := context.Background()
	if _, err := e.st.Pool().Exec(ctx, `UPDATE homes SET uid=10001,gid=10001,initialized=true,backend_kind='longhorn',storage_class='lab-home-longhorn',csi_driver='driver.longhorn.io',namespace=$2,claim=$3,volume_name=$4,enforce='longhorn' WHERE coder_user_id=$1`, owner, model.NamespaceFor(owner), model.HomeClaim(owner), "pvc-"+uuid.NewString()); err != nil {
		t.Fatal(err)
	}
	if _, err := e.st.Pool().Exec(ctx, `UPDATE budgets SET gpu_standard=1 WHERE coder_user_id=$1`, owner); err != nil {
		t.Fatal(err)
	}
	spec := map[string]any{"project": "vision", "script": "train.py", "minutes": 15, "cpu": 1, "memory_gib": 2, "args": []string{"--epochs", "5"}}
	key := uuid.NewString()
	post := func(body map[string]any, want int) []byte {
		b, _ := json.Marshal(body)
		req, _ := http.NewRequest("POST", e.public.URL+jobs, bytes.NewReader(b))
		req.Header.Set("Coder-Session-Token", token)
		req.Header.Set("Idempotency-Key", key)
		res, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		defer res.Body.Close()
		out, _ := io.ReadAll(res.Body)
		if res.StatusCode != want {
			t.Fatalf("expected %d got %d %s", want, res.StatusCode, out)
		}
		return out
	}
	spec["gpu_count"] = 2
	post(spec, 400)
	e.srv.TrainingHardware = true
	if code, data := e.userDo(t, "GET", "/api/v2/lab/platform/training/capabilities", token, nil); code != 200 || !bytes.Contains(data, []byte(`"max_cards":2`)) ||
		!bytes.Contains(data, []byte(`"cuda":"12.8"`)) || !bytes.Contains(data, []byte(`"torchrun"`)) || !bytes.Contains(data, []byte(`"examples":["linear"]`)) {
		t.Fatal(code, string(data))
	}
	delete(spec, "gpu_count")
	for field, value := range map[string]any{"gpu_count": 3, "launcher": "torchrun", "node": "lab-t4-01", "placement": map[string]any{}, "gpu_type_id": "unknown",
		"gpu_tier": "premium", "min_gpu_memory_gib": 16, "environment": "other"} {
		spec[field] = value
		key = uuid.NewString()
		post(spec, 400)
		delete(spec, field)
	}
	key = uuid.NewString()
	spec["gpu_count"] = 0
	post(spec, 400)
	delete(spec, "gpu_count")
	e.srv.TrainingHardware = false
	key = uuid.NewString()
	var j model.TrainingJob
	spec["project_source"] = "exchange"
	post(spec, 403)
	e.srv.ExchangeEnabled, e.srv.TrainingExchange = true, true
	key = uuid.NewString()
	post(spec, 403) // no matching exchange binding
	delete(spec, "project_source")
	spec["exchange"] = map[string]any{"storage_id": "untrusted"}
	key = uuid.NewString()
	post(spec, 400)
	delete(spec, "exchange")
	key = uuid.NewString()
	first := post(spec, 201)
	if json.Unmarshal(first, &j) != nil || j.ID == uuid.Nil || j.Status != "submitted" || bytes.Contains(first, []byte("volume")) {
		t.Fatal(string(first))
	}
	e.srv.TrainingHardware = true
	var replay model.TrainingJob
	if json.Unmarshal(post(spec, 201), &replay) != nil || replay.ID != j.ID || replay.Status != j.Status {
		t.Fatal("duplicate")
	}
	for actor, expected := range map[string]int{token: 1, second: 0} {
		status, data := e.userDo(t, "GET", jobs+"?limit=1", actor, nil)
		var page struct {
			Items []model.TrainingJob `json:"items"`
			Next  json.RawMessage     `json:"next_cursor"`
		}
		if status != 200 || json.Unmarshal(data, &page) != nil || len(page.Items) != expected ||
			string(page.Next) != "null" || bytes.Contains(data, []byte("log_tail")) {
			t.Fatal(status, string(data))
		}
	}
	e.srv.TrainingOwners[owner] = false
	post(spec, 404)
	e.srv.TrainingOwners[owner] = true
	key = uuid.NewString()
	spec["image"] = "some-user-input"
	post(spec, 400)
	if status, _ := e.userDo(t, "GET", jobs+"/"+j.ID.String(), second, nil); status != 404 {
		t.Fatal(status)
	}
	if status, _ := e.userDo(t, "POST", jobs+"/"+j.ID.String()+"/cancel", second, nil); status != 404 {
		t.Fatal(status)
	}
	if status, _ := e.serviceDo(t, "POST", "/internal/v1/training/poll", runtimeToken, nil); status != 200 {
		t.Fatal(status)
	}
	if status, out := e.userDo(t, "POST", jobs+"/"+j.ID.String()+"/cancel", token, nil); status != 200 || !bytes.Contains(out, []byte("stopping")) {
		t.Fatal(status, string(out))
	}
}
