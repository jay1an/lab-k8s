package store_test

import (
	"context"
	"encoding/json"
	"testing"
	"time"
)

func TestR35TwoPureT4NodesTotalFour(t *testing.T) {
	st := newStore(t)
	ctx := context.Background()
	if _, err := st.Pool().Exec(ctx, `UPDATE gpu_types SET observed_at=NULL`); err != nil {
		t.Fatal(err)
	}
	now := time.Now().UTC()
	labels, devs := r35Good(now, 2)
	var doc map[string]any
	if err := json.Unmarshal(r35Snapshot(now, labels, devs), &doc); err != nil {
		t.Fatal(err)
	}
	first := doc["nodes"].([]any)[0].(map[string]any)
	second := map[string]any{}
	for k, v := range first {
		second[k] = v
	}
	second["name"] = "lab-t4-02"
	// The second physical node has the same model but different device UUIDs.
	_, secondDevices := r35Good(now, 2)
	second["gpu_devices"] = secondDevices
	doc["nodes"] = append(doc["nodes"].([]any), second)
	raw, err := json.Marshal(doc)
	if err != nil {
		t.Fatal(err)
	}
	out, err := st.RefreshGPUFromSnapshot(ctx, raw, now)
	if err != nil {
		t.Fatal(err)
	}
	g := out["tesla-t4-16gb"]
	if g == nil || g.Total == nil || *g.Total != 4 || g.Available == nil || *g.Available != 4 || !g.NodeSelectorsVerified {
		t.Fatalf("two pure T4 nodes: %+v", g)
	}
}
