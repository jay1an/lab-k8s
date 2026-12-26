package policy

import (
	"encoding/json"
	"os"
	"testing"

	"lab.example.org/lab-runtime/internal/exchangevolume/binding"
)

func TestR50SharedFixtureDecodesExchange(t *testing.T) {
	raw, err := os.ReadFile("testdata/r50_exchange_fixtures.json")
	if err != nil {
		t.Fatal(err)
	}
	var rows []struct {
		Pending struct {
			Exchange ExchangeProjection `json:"exchange"`
		} `json:"pending"`
		Ready struct {
			Exchange ExchangeProjection `json:"exchange"`
		} `json:"ready"`
		Revoked struct {
			Exchange ExchangeProjection `json:"exchange"`
		} `json:"revoked"`
	}
	if err := json.Unmarshal(raw, &rows); err != nil {
		t.Fatal(err)
	}
	if len(rows) != 2 {
		t.Fatalf("rows=%d", len(rows))
	}
	for _, row := range rows {
		if row.Pending.Exchange.Phase != "pending" || row.Ready.Exchange.PVCUID == "" || row.Revoked.Exchange.Phase != "revoked" {
			t.Fatalf("bad fixture decode: %+v", row)
		}
		if err := binding.ValidateName(row.Ready.Exchange.StorageID, row.Ready.Exchange.Claim); err != nil {
			t.Fatal(err)
		}
	}
}
