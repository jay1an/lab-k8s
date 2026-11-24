package policy

import "testing"

func ssdUser(ssd *SSDProjection) User {
	u := User{UserID: "77777777-7777-4777-8777-777777777777", Namespace: NamespaceFor("77777777-7777-4777-8777-777777777777"), SSD: ssd}
	return u
}

func TestSSDProjectionValidation(t *testing.T) {
	uid := "77777777-7777-4777-8777-777777777777"
	ns := NamespaceFor(uid)
	valid := &SSDProjection{OwnerID: uid, Namespace: ns, Status: "READY", Claim: "ssd-1", UID: ptrInt64(10001), GID: ptrInt64(10001)}
	if err := ssdUser(valid).Validate(); err != nil {
		t.Fatalf("a complete READY space must validate: %v", err)
	}
	if err := ssdUser(nil).Validate(); err != nil {
		t.Fatalf("no SSD must stay compatible: %v", err)
	}
	if err := ssdUser(&SSDProjection{Status: "PENDING"}).Validate(); err != nil {
		t.Fatalf("a pending space without claim must validate: %v", err)
	}
	for name, ssd := range map[string]*SSDProjection{
		"wrong owner":     {OwnerID: "88888888-8888-4888-8888-888888888888", Namespace: ns, Status: "READY", Claim: "ssd-1", UID: ptrInt64(1), GID: ptrInt64(1)},
		"wrong namespace": {OwnerID: uid, Namespace: "coder-u-x", Status: "READY", Claim: "ssd-1", UID: ptrInt64(1), GID: ptrInt64(1)},
		"ready no claim":  {OwnerID: uid, Namespace: ns, Status: "READY", UID: ptrInt64(10001), GID: ptrInt64(10001)},
		"ready no uid":    {OwnerID: uid, Namespace: ns, Status: "READY", Claim: "ssd-1", GID: ptrInt64(10001)},
		"unknown status":  {OwnerID: uid, Namespace: ns, Status: "MAGIC"},
	} {
		if err := ssdUser(ssd).Validate(); err == nil {
			t.Fatalf("%s must be rejected", name)
		}
	}
}

func ptrInt64(v int64) *int64 { return &v }
