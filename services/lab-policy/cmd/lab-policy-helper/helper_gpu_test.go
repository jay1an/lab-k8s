package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"testing"

	"github.com/google/uuid"
)

func runHelperAgainst(t *testing.T, url string, response map[string]any) (int, string, string) {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		_ = json.NewEncoder(w).Encode(response)
	}))
	defer server.Close()
	uid, ws, build := uuid.New(), uuid.New(), uuid.New()
	raw, _ := json.Marshal(map[string]string{"owner_id": uid.String(), "template_id": uuid.NewString(),
		"workspace_name": "gpu", "transition": "start"})
	cmd := exec.Command(helperBin)
	cmd.Env = append(os.Environ(), "LAB_POLICY_INTERNAL_URL="+server.URL,
		"LAB_POLICY_PROVISIONER_TOKEN=test", "CODER_WORKSPACE_ID="+ws.String(),
		"CODER_WORKSPACE_BUILD_ID="+build.String())
	cmd.Stdin = bytes.NewReader(raw)
	var out, errb bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &errb
	err := cmd.Run()
	code := 0
	if err != nil {
		if ee, ok := err.(*exec.ExitError); ok {
			code = ee.ExitCode()
		} else {
			t.Fatal(err)
		}
	}
	return code, out.String(), errb.String()
}

func TestHelperMapsGPUObjectToStrings(t *testing.T) {
	resp := map[string]any{"allow": true, "reservation": map[string]any{"id": uuid.NewString()},
		"spec_revision": 1, "build_id": uuid.NewString(), "namespace": "coder-u-x",
		"uid": 10001, "gid": 10001,
		"gpu": map[string]any{"type_id": "tesla-t4-16gb", "count": 1,
			"node_selector":        map[string]string{"lab.example/gpu-model": "Tesla-T4"},
			"visible_memory_bytes": 16106127360, "nominal_memory_bytes": 17179869184,
			"whole_card": true, "mixed_card_node": false}}
	code, out, errs := runHelperAgainst(t, "", resp)
	if code != 0 {
		t.Fatalf("helper exit %d: %s", code, errs)
	}
	var result map[string]string
	if err := json.Unmarshal([]byte(out), &result); err != nil {
		t.Fatal(err)
	}
	if result["gpu_type_id"] != "tesla-t4-16gb" || result["gpu_count"] != "1" ||
		result["gpu_visible_memory_bytes"] != "16106127360" || result["gpu_whole_card"] != "true" ||
		result["gpu_mixed_card_node"] != "false" || result["gpu_node_selector_json"] == "" {
		t.Fatalf("GPU fields not mapped: %#v", result)
	}
	// A GPU response without trusted selector must fail closed.
	resp["gpu"] = map[string]any{"type_id": "tesla-t4-16gb", "count": 1, "whole_card": true,
		"visible_memory_bytes": 16106127360, "nominal_memory_bytes": 17179869184}
	code, _, _ = runHelperAgainst(t, "", resp)
	if code == 0 {
		t.Fatal("helper accepted GPU response without selector")
	}
}
