package leader

import (
	"testing"
	"time"
)

// Kubernetes coordination/v1 Lease uses metav1.MicroTime, whose decoder
// rejects RFC3339Nano values with more than six fractional digits.
func TestCoordinatorLeaseWireUsesKubernetesMicroTime(t *testing.T) {
	e := Elector{Namespace: "lab-runtime-system", Name: "lab-runtime"}
	stamp := time.Date(2026, 11, 18, 4, 0, 30, 379075318, time.UTC)
	for _, rv := range []string{"", "10"} {
		obj := e.leaseObject("runtime-pod", stamp, rv)
		spec := obj["spec"].(map[string]any)
		for _, key := range []string{"acquireTime", "renewTime"} {
			wire := spec[key].(string)
			if _, err := time.Parse("2006-01-02T15:04:05.000000Z07:00", wire); err != nil {
				t.Errorf("%s resourceVersion=%q is rejected by Kubernetes MicroTime: %v", key, rv, err)
			}
		}
	}
}
