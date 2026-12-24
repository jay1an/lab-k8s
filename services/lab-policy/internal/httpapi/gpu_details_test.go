package httpapi_test

import (
	"bytes"
	"io"
	"net/http"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/coder"
)

func TestResourceGPUDetailsAreNegotiated(t *testing.T) {
	raw := mutateSnapshot(t, func(doc map[string]any) {
		node := doc["nodes"].([]any)[0].(map[string]any)
		devices := node["gpu_devices"].([]any)
		devices[0].(map[string]any)["details"] = map[string]any{"driver": "580.178.04", "driver_cuda": "13.0", "compute_capability": "7.5", "power_w": 36.4}
		devices[1].(map[string]any)["details"] = map[string]any{"driver": "invalid driver"}
	})
	e, _ := r5Env(t, staticResources{raw: raw}, staticWorkspaces{})
	token := e.login(t, coder.User{ID: uuid.New(), Username: "reader", Status: "active"})
	for _, enabled := range []bool{false, true} {
		req, _ := http.NewRequest("GET", e.public.URL+"/api/v2/lab/platform/resources/snapshot", nil)
		req.Header.Set("Coder-Session-Token", token)
		if enabled {
			req.Header.Set("X-Lab-GPU-Details", "1")
		}
		res, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		body, _ := io.ReadAll(res.Body)
		res.Body.Close()
		if res.StatusCode != 200 || bytes.Contains(body, []byte("invalid driver")) ||
			bytes.Contains(body, []byte("580.178.04")) != enabled || bytes.Contains(body, []byte(`"power_w":36.4`)) != enabled {
			t.Fatal(res.StatusCode, string(body))
		}
	}
}
