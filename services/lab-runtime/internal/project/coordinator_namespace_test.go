package project

import "testing"

func TestCoordinatorAllNamespacedObjectsCarryTheirOwnerNamespace(t *testing.T) {
	st := state()
	want := "coder-u-" + st.Users[0].UserID
	for _, object := range UserObjects(st, st.Users[0]) {
		if !object.Resource.Namespaced {
			continue
		}
		metadata := object.Body["metadata"].(map[string]any)
		if object.Namespace != want || metadata["namespace"] != want {
			t.Errorf("%s/%s loses namespace in URL or body: route=%q metadata=%v, want %s",
				object.Resource.Plural, object.Name, object.Namespace, metadata["namespace"], want)
		}
	}
}
