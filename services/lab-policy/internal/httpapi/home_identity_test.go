package httpapi_test

import (
	"bytes"
	"testing"

	"github.com/google/uuid"
)

func TestStorageIdentityValidationAndReplay(t *testing.T) {
	e := newEnv(t)
	a, b := uuid.New(), uuid.New()
	for _, id := range []uuid.UUID{a, b} {
		if _, err := e.st.EnsureSubject(t.Context(), id, "user-"+id.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
	}
	register := func(want int, owner uuid.UUID, uid, gid int64, login string, extra bool) []byte {
		t.Helper()
		request := map[string]any{"owner_id": owner, "uid": uid, "gid": gid, "linux_username": login}
		if extra {
			request["undocumented"] = true
		}
		code, body := e.serviceDo(t, "POST", "/internal/v1/storage/home/identities", storageToken, request)
		if code != want {
			t.Errorf("uid %d, gid %d: want %d, got %d %s", uid, gid, want, code, body)
		}
		return body
	}
	register(400, a, 1<<31, 31001, "alpha", false)
	register(400, a, 31001, 1<<31, "alpha", false)
	register(400, a, 31001, 65534, "alpha", false)
	register(400, a, 31001, 31001, "   ", false)
	register(400, a, 31001, 31001, "alpha", true)
	register(400, uuid.Nil, 31001, 31001, "alpha", false)
	register(404, uuid.New(), 31001, 31001, "alpha", false)
	original := register(201, a, 31001, 31001, "alpha", false)
	retry := register(201, a, 31001, 31001, "alpha", false)
	if !bytes.Equal(original, retry) {
		t.Error("different replay response")
	}
	for _, body := range [][]byte{
		register(409, b, 31001, 31001, "beta", false),
		register(409, b, 32001, 32001, "alpha", false),
	} {
		if bytes.Contains(body, []byte(a.String())) || bytes.Contains(body, []byte("alpha")) {
			t.Fatal("disclosed another registration")
		}
	}
	register(201, b, 32001, 32001, "beta", false)
}

func TestStorageIdentityCrossBackend(t *testing.T) {
	e := newEnv(t)
	a, b := uuid.New(), uuid.New()
	for _, id := range []uuid.UUID{a, b} {
		if _, err := e.st.EnsureSubject(t.Context(), id, "member-"+id.String()[:8], ""); err != nil {
			t.Fatal(err)
		}
	}
	const home = "/internal/v1/storage/home/identities"
	const ssd = "/internal/v1/storage/ssd/identities"
	request := func(path string, owner uuid.UUID, uid, gid, project, want int) {
		t.Helper()
		body := map[string]any{"owner_id": owner, "uid": uid, "gid": gid}
		if path == home {
			body["linux_username"] = "h-" + owner.String()[:8]
		} else {
			body["project_id"] = project
			body["backend_id"] = "test-ssd-a"
		}
		code, res := e.serviceDo(t, "POST", path, storageToken, body)
		if code != want {
			t.Errorf("%s (%d/%d/%d) got %d %s, want %d", path, uid, gid, project, code, res, want)
		}
	}
	request(ssd, a, 65534, 21001, 110000, 400)
	request(ssd, a, 21000, 21001, 110000, 201)
	request(ssd, a, 21000, 21001, 110000, 201)
	// The old interface used to silently change an existing project's numbers.
	request(ssd, a, 21000, 21001, 110001, 409)
	request(ssd, a, 22000, 22000, 110000, 409)
	request(home, b, 21001, 23000, 0, 409)
	request(home, a, 21000, 22000, 0, 409)
	request(home, a, 21000, 21001, 0, 201)
	request(home, b, 23000, 23000, 0, 201)
	request(ssd, b, 23000, 21000, 110002, 409)
	request(ssd, b, 23000, 23000, 110000, 409)
	request(ssd, b, 23000, 23000, 110001, 201)
}
