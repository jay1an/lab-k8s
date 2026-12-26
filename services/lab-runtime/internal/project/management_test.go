package project

import (
	"testing"

	"lab.internal/resource-accounting"
)

func TestDAVBudgetMatchesExactResourceProfile(t *testing.T) {
	r := accounting.Requirements{
		Requests: map[string]string{"cpu": "0.1", "memory": "128Mi", "ephemeral-storage": "64Mi"},
		Limits:   map[string]string{"cpu": "250m", "memory": "256Mi", "ephemeral-storage": "128Mi"},
	}
	if !ValidDAVBudget(r, false) || !ValidDAVBudget(r, true) {
		t.Fatal("standard template")
	}
	for _, cpu := range []string{"1", "1000m"} {
		r.Limits["cpu"] = cpu
		if ValidDAVBudget(r, false) || !ValidDAVBudget(r, true) {
			t.Fatalf("burst limit %s", cpu)
		}
	}
	for _, cpu := range []string{"99.1m", "100000001n", "100.0001m", "0.09999999999999999999999"} {
		r.Requests["cpu"] = cpu
		if ValidDAVBudget(r, true) {
			t.Errorf("accepted wrong CPU request %s", cpu)
		}
	}
	r.Requests["cpu"] = "100m"
	r.Requests[accounting.GPU] = "1"
	if ValidDAVBudget(r, true) {
		t.Fatal("management service cannot request GPUs")
	}
}
