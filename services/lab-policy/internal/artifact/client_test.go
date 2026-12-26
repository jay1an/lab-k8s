package artifact

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/model"
)

func TestPersonalStoreRefusesInvalidResponses(t *testing.T) {
	id := uuid.New()
	for name, body := range map[string]string{
		"wrong id":       fmt.Sprintf(`{"id":"%s","status":"uploading","offset":0,"size_bytes":1}`, uuid.New()),
		"missing offset": fmt.Sprintf(`{"id":"%s","status":"uploading","size_bytes":1}`, id),
		"null size":      fmt.Sprintf(`{"id":"%s","status":"uploading","offset":0,"size_bytes":null}`, id),
		"string offset":  fmt.Sprintf(`{"id":"%s","status":"uploading","offset":"0","size_bytes":1}`, id),
		"fraction":       fmt.Sprintf(`{"id":"%s","status":"uploading","offset":0.5,"size_bytes":1}`, id),
		"two objects":    fmt.Sprintf(`{"id":"%s","status":"uploading","offset":0,"size_bytes":1}{}`, id),
		"too long":       fmt.Sprintf(`{"id":"%s","status":"uploading","offset":0,"size_bytes":1}`, id) + strings.Repeat(" ", maxResponse),
	} {
		t.Run(name, func(t *testing.T) {
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				io.WriteString(w, body)
			}))
			defer srv.Close()
			_, err := (Client{URL: srv.URL}).Get(context.Background(), id)
			if !errors.Is(err, ErrResponse) {
				t.Fatalf("invalid response accepted: %v", err)
			}
		})
	}
}

func TestPersonalStorePrivateProtocol(t *testing.T) {
	id := uuid.New()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("Authorization") != "Bearer synthetic" {
			t.Error("missing service identity")
		}
		prefix := "/v1/artifacts/" + id.String()
		switch r.URL.Path {
		case prefix:
			http.Redirect(w, r, "/unexpected", http.StatusTemporaryRedirect)
		case prefix + "/complete", prefix + "/retry", prefix + "/revoke":
			body, _ := io.ReadAll(r.Body)
			if r.Method != http.MethodPost || string(body) != "{}" || r.Header.Get("Content-Type") != "application/json" {
				t.Error("invalid action request")
			}
			status := "checking"
			if strings.HasSuffix(r.URL.Path, "/revoke") {
				status = "revoked"
			}
			json.NewEncoder(w).Encode(Receipt{ID: id, Status: status, SizeBytes: 3, Offset: 3})
		default:
			t.Error("private request followed redirect")
		}
	}))
	defer srv.Close()
	client := Client{URL: srv.URL + "/", Token: "synthetic"}
	ctx := context.Background()
	var status *HTTPError
	if _, err := client.Get(ctx, id); !errors.As(err, &status) || status.Status != 307 {
		t.Fatalf("redirect: %v", err)
	}
	if _, err := client.Complete(ctx, id); err != nil {
		t.Fatal(err)
	}
	if _, err := client.Retry(ctx, id); err != nil {
		t.Fatal(err)
	}
	if err := client.Revoke(ctx, id); err != nil {
		t.Fatal(err)
	}
}

func TestPersonalUploadReceipts(t *testing.T) {
	hash := strings.Repeat("a", 64)
	digest := "sha256:" + hash
	p := model.PersonalImage{ID: uuid.New(), Source: "upload", Status: "uploading", Offset: ChunkBytes, SizeBytes: ChunkBytes + 1, ChunkHashes: []string{hash}}
	valid := Receipt{ID: p.ID, Status: "uploading", SizeBytes: p.SizeBytes, Offset: p.Offset, ChunkHashes: []string{hash}}
	if err := valid.Validate(&p); err != nil {
		t.Fatal(err)
	}
	for name, mutate := range map[string]func(*Receipt){
		"wrong object":      func(r *Receipt) { r.ID = uuid.New() },
		"resized":           func(r *Receipt) { r.SizeBytes++ },
		"rewind":            func(r *Receipt) { r.Offset = 0; r.ChunkHashes = nil },
		"no resume hash":    func(r *Receipt) { r.ChunkHashes = nil },
		"different hash":    func(r *Receipt) { r.ChunkHashes = []string{strings.Repeat("b", 64)} },
		"extra hashes":      func(r *Receipt) { r.ChunkHashes = []string{hash, hash} },
		"short hash":        func(r *Receipt) { r.Offset++; r.ChunkHashes = []string{hash, "f"} },
		"premature check":   func(r *Receipt) { r.Status = "checking" },
		"unverified digest": func(r *Receipt) { r.Digest = digest },
		"no checks":         func(r *Receipt) { r.Status = "verified"; r.Offset++; r.Digest = digest; r.ChunkHashes = nil },
		"failed check": func(r *Receipt) {
			r.Status = "verified"
			r.Offset++
			r.Digest = digest
			r.ChunkHashes = nil
			r.Checks = []model.PersonalImageCheck{{Name: "probe"}}
		},
		"storage approval": func(r *Receipt) { r.Offset++; r.Status = "ready"; r.ChunkHashes = nil },
	} {
		t.Run(name, func(t *testing.T) {
			receipt := valid
			mutate(&receipt)
			if err := receipt.Validate(&p); !errors.Is(err, ErrResponse) {
				t.Fatalf("unexpected receipt result: %v", err)
			}
		})
	}
	registry := model.PersonalImage{ID: uuid.New(), Source: "registry", Status: "checking"}
	remote := Receipt{ID: registry.ID, Status: "verified", Digest: digest, SizeBytes: 11, Checks: []model.PersonalImageCheck{{Name: "manifest", OK: true}}}
	if err := remote.Validate(&registry); err != nil {
		t.Fatal(err)
	}
	registry.Digest = "sha256:" + strings.Repeat("b", 64)
	if err := remote.Validate(&registry); !errors.Is(err, ErrResponse) {
		t.Fatal("digest changed")
	}
}
