package desired

import "testing"

func r50Exchange(uid int64, storageID string) *Exchange {
	return &Exchange{StorageID: storageID, Claim: "exchange-" + storageID, PosixUID: uid,
		CapacityBytes: ExchangeCapacityBytes, Generation: 1, Phase: "pending"}
}

func TestR50ExchangeHashAndValidation(t *testing.T) {
	s := fullState()
	s.Users[0].Home.UID = 31011
	s.Users[0].Home.GID = 31011
	s.Users[0].Exchange = r50Exchange(31011, "11111111111111111111111111111111")
	if err := s.Validate(); err != nil {
		t.Fatal(err)
	}
	before := s.Users[0].Hash()
	s.Users[0].Exchange.Generation = 2
	if s.Users[0].Hash() == before {
		t.Fatal("exchange change must change projection hash")
	}
	s.Users[0].Exchange.Phase = "ready"
	if err := s.Validate(); err == nil {
		t.Fatal("ready without evidence accepted")
	}
	s.Users[0].Exchange.PVCUID, s.Users[0].Exchange.VolumeHandle = "pvc", "handle"
	if err := s.Validate(); err != nil {
		t.Fatal(err)
	}
	dup := s.Users[0]
	dup.UserID = "00000000-0000-4000-8000-000000000002"
	s.Users = append(s.Users, dup)
	if err := s.Validate(); err == nil {
		t.Fatal("duplicate exchange accepted")
	}
}

func TestR50ExchangeRejectsBadIdentity(t *testing.T) {
	s := fullState()
	s.Users[0].Home.UID = 31011
	s.Users[0].Home.GID = 31011
	s.Users[0].Exchange = r50Exchange(31012, "11111111111111111111111111111111")
	if err := s.Validate(); err == nil {
		t.Fatal("mismatched home uid accepted")
	}
	s.Users[0].Exchange = r50Exchange(31011, "not-hex")
	if err := s.Validate(); err == nil {
		t.Fatal("bad storage id accepted")
	}
}
