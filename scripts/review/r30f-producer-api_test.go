package httpapi_test

import (
	"context"
	"encoding/json"
	"os"
	"testing"
	"time"

	"github.com/google/uuid"
)

func TestCoordinatorStorageProducerR30F(t *testing.T) {
	raw, err := os.ReadFile(os.Getenv("R30_PRODUCER_CASES"))
	if err != nil {
		t.Fatal(err)
	}
	var cases []struct {
		Name             string         `json:"name"`
		Kind             string         `json:"kind"`
		RegisteredVolume string         `json:"registered_volume"`
		Document         map[string]any `json:"document"`
	}
	if err := json.Unmarshal(raw, &cases); err != nil {
		t.Fatal(err)
	}
	for _, tc := range cases {
		t.Run(tc.Name, func(t *testing.T) {
			e := newEnv(t)
			owner, err := uuid.Parse(tc.Document["owner_id"].(string))
			if err != nil {
				t.Fatal(err)
			}
			if _, err := e.st.EnsureSubject(context.Background(), owner, "r30f-chain", ""); err != nil {
				t.Fatal(err)
			}
			_, err = e.st.Pool().Exec(context.Background(), `UPDATE homes SET status='READY',backend_kind=$2,project_id=100000,volume_name=$3 WHERE coder_user_id=$1`, owner, tc.Kind, tc.RegisteredVolume)
			if err != nil {
				t.Fatal(err)
			}
			// Only align the fixture clock with the HTTP harness. Keep the producer's fields and values.
			at := e.now.Add(-time.Minute).Format(time.RFC3339)
			tc.Document["observed_at"] = at
			for _, key := range []string{"usage", "location"} {
				if item, ok := tc.Document[key].(map[string]any); ok {
					item["observed_at"] = at
				}
			}
			code, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/observations", storageToken, tc.Document)
			if code != 200 {
				t.Fatalf("actual producer document rejected: HTTP %d %s", code, body)
			}
			loc, err := e.st.GetHomeStorageLocation(context.Background(), owner, tc.RegisteredVolume)
			if err != nil || len(loc.Nodes) == 0 {
				t.Fatalf("no stored location after accepted producer document: %v", err)
			}
		})
	}
}
