package main

import "testing"

func TestR38ApprovedOfflineImages(t *testing.T) {
	good := "lab.local/gpu-dev@sha256:" + "c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed"
	out, err := parseApprovedOfflineImages(good)
	if err != nil || len(out) != 1 || out[0] != good {
		t.Fatalf("good: %v %v", out, err)
	}
	for _, bad := range []string{"lab.local/gpu-dev:latest", "lab.local/gpu-dev:v1@sha256:" + "c6520313a2c23698f88cc0d69fde6c1b35f1a9eb65bfb475729b69b633420fed", "lab.local/gpu-dev@sha256:abc"} {
		if _, err := parseApprovedOfflineImages(bad); err == nil {
			t.Fatalf("accepted %q", bad)
		}
	}
}
