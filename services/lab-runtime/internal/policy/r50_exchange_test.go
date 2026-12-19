package policy

import (
	"encoding/json"
	"strings"
	"testing"
)

func exchangeUser() User {
	uid := int64(31011)
	return User{
		UserID: "00000000-0000-4000-8000-000000000001", Namespace: "coder-u-00000000-0000-4000-8000-000000000001",
		Home: HomeProjection{Claim: HomeClaimFor("00000000-0000-4000-8000-000000000001"), UID: &uid, GID: &uid},
		Exchange: &ExchangeProjection{StorageID: strings.Repeat("1", 32), Claim: "exchange-" + strings.Repeat("1", 32),
			PosixUID: 31011, CapacityBytes: ExchangeCapacityBytes, Generation: 1, Phase: "pending"},
	}
}

func TestR50ExchangeProjectionDecodeAndValidation(t *testing.T) {
	u := exchangeUser()
	if err := u.Validate(); err != nil {
		t.Fatal(err)
	}
	raw, _ := json.Marshal(u)
	var decoded User
	if err := json.Unmarshal(raw, &decoded); err != nil {
		t.Fatal(err)
	}
	if decoded.Exchange == nil || decoded.Exchange.StorageID != u.Exchange.StorageID || decoded.Exchange.Phase != "pending" {
		t.Fatalf("decoded %+v", decoded.Exchange)
	}
	// Omission stays the legacy protocol.
	legacy := exchangeUser()
	legacy.Exchange = nil
	if err := legacy.Validate(); err != nil {
		t.Fatalf("legacy rejected: %v", err)
	}
	cases := map[string]func(*ExchangeProjection){
		"unknown-phase":    func(e *ExchangeProjection) { e.Phase = "enabled" },
		"pending-evidence": func(e *ExchangeProjection) { e.PVCUID = "x" },
		"bad-storage":      func(e *ExchangeProjection) { e.StorageID = "XYZ" },
		"bad-claim":        func(e *ExchangeProjection) { e.Claim = "exchange-other" },
		"bad-capacity":     func(e *ExchangeProjection) { e.CapacityBytes = 1 },
		"bad-uid":          func(e *ExchangeProjection) { e.PosixUID = 99 },
		"bad-generation":   func(e *ExchangeProjection) { e.Generation = 0 },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			u := exchangeUser()
			mutate(u.Exchange)
			if err := u.Validate(); err == nil {
				t.Fatal("invalid exchange accepted")
			}
		})
	}
	ready := exchangeUser()
	ready.Exchange.Phase = "ready"
	ready.Exchange.PVCUID = "pvc"
	ready.Exchange.VolumeHandle = "handle"
	if err := ready.Validate(); err != nil {
		t.Fatal(err)
	}
	ready.Exchange.VolumeHandle = ""
	if err := ready.Validate(); err == nil {
		t.Fatal("ready exchange without handle accepted")
	}
}

func TestR50ExchangeDuplicatesAndHomeIdentity(t *testing.T) {
	u := exchangeUser()
	bad := exchangeUser()
	bad.UserID = "00000000-0000-4000-8000-000000000002"
	bad.Namespace = NamespaceFor(bad.UserID)
	s := DesiredState{APIVersion: APIVersion, Kind: KindWant, Version: 1, Revision: 1, Users: []User{u, bad}}
	s.Provisioner.Namespace, s.Provisioner.ServiceAccount = "lab", "coder"
	s.Coder.Namespace, s.Coder.ServicePort = "lab", 1
	if err := s.Validate(); err == nil {
		t.Fatal("duplicate exchange accepted")
	}
}
