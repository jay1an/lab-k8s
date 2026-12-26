package httpapi_test

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

const personalAPI = "/api/v2/lab/platform/personal-images"

// The artifact service answers after another request committed a final
// decision. Neither a detail refresh nor a list refresh may reopen that row.
func TestPersonalLateReceipt(t *testing.T) {
	for _, test := range []struct {
		name, status string
		list         bool
	}{
		{"revoked", "revoked", false}, {"reviewed", "pending", true},
	} {
		t.Run(test.name, func(t *testing.T) {
			e := newEnv(t)
			e.srv.PersonalImagesEnabled = true
			e.srv.PersonalImagesMaxBytes = 8 << 20
			owner := uuid.New()
			tok := e.login(t, coder.User{ID: owner, Username: "test-owner", Status: "active"})
			digest := "sha256:" + strings.Repeat("a", 64)
			otherDigest := "sha256:" + strings.Repeat("b", 64)
			s := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				id, err := uuid.Parse(strings.TrimPrefix(r.URL.Path, "/v1/artifacts/"))
				if err != nil {
					t.Error(err)
					http.NotFound(w, r)
					return
				}
				msg := map[string]any{"id": id, "status": "uploading", "size_bytes": 5, "offset": 0}
				if r.Method == http.MethodGet {
					ctx := r.Context()
					p, err := e.st.GetPersonalImage(ctx, id)
					if err != nil || p == nil || p.Status != "uploading" {
						t.Errorf("unexpected storage poll %v", err)
						return
					}
					checks := []model.PersonalImageCheck{{Name: "runtime", OK: true}}
					p, err = e.st.RecordArtifact(ctx, p, artifact.Receipt{
						ID: id, SizeBytes: 5, Offset: 5, Status: "verified", Digest: digest, Checks: checks}, e.now)
					if err != nil {
						t.Error(err)
						return
					}
					l, err := e.st.ClaimPersonalImageJob(ctx, "first", []string{"node"}, time.Minute, e.now)
					if err != nil || l == nil {
						t.Errorf("claim %v", err)
						return
					}
					if test.status == "revoked" {
						_, err = e.st.ClosePersonalImage(ctx, p, store.WithdrawImage, "final choice", e.now)
						if err != nil {
							t.Error(err)
							return
						}
					} else {
						ok, err := e.st.CommitPersonalImageJob(ctx, *l, store.ImageJobResult{OK: true, Checks: checks, Reason: "final choice"}, e.now)
						if !ok || err != nil {
							t.Errorf("decision failed %v %v", ok, err)
							return
						}
					}
					msg["checks"] = checks
					msg["status"], msg["digest"], msg["offset"] = "verified", otherDigest, 5
				}
				_ = json.NewEncoder(w).Encode(msg)
			}))
			defer s.Close()
			e.srv.ImageStorage.URL = s.URL
			code, raw := e.userDo(t, http.MethodPost, personalAPI, tok, map[string]any{"name": "draft", "pool": "cpu", "source": "upload", "size_bytes": 5})
			var created struct{ ID uuid.UUID }
			if code != 201 || json.Unmarshal(raw, &created) != nil || created.ID == uuid.Nil {
				t.Fatalf("create: %d %s", code, raw)
			}
			path := personalAPI + "/" + created.ID.String()
			if test.list {
				path = personalAPI
			}
			code, raw = e.userDo(t, http.MethodGet, path, tok, nil)
			if code, _ := e.userDo(t, http.MethodGet, path, tok, nil); code != 200 {
				t.Errorf("repeat GET: %d", code)
			}
			ctx := context.Background()
			p, err := e.st.GetPersonalImage(ctx, created.ID)
			if err != nil || p == nil {
				t.Fatal(err)
			}
			if p.Status != test.status || p.Digest != digest || p.Reason != "final choice" {
				t.Errorf("late response changed %s to %s; digest preserved = %t", test.status, p.Status, p.Digest == digest)
			}
			if code != 200 || !strings.Contains(string(raw), "\"status\":\""+test.status+"\"") {
				t.Errorf("response disagreed with decision: %d %s", code, raw)
			}
			if job, err := e.st.ClaimPersonalImageJob(ctx, "test", []string{"node"}, time.Minute, e.now); err != nil || job != nil {
				t.Errorf("unexpected work queued: %t %v", job != nil, err)
			}
		})
	}
}
