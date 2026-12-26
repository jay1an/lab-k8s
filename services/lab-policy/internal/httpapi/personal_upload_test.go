package httpapi_test

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/google/uuid"
	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/model"
	"lab.internal/lab-policy/internal/store"
)

func personalUpload(t *testing.T, size int64) (*env, string, *model.PersonalImage) {
	t.Helper()
	e := newEnv(t)
	e.srv.PersonalImagesEnabled = true
	owner := uuid.New()
	tok := e.login(t, coder.User{ID: owner, Username: "image-student", Status: "active"})
	if _, err := e.st.EnsureSubject(context.Background(), owner, "image-student", ""); err != nil {
		t.Fatal(err)
	}
	p, err := e.st.CreatePersonalImage(context.Background(), store.PersonalImageCreateInput{
		OwnerID: owner, Name: "test image", Pool: model.PoolCPU, Source: "upload", SizeBytes: size, Now: e.now})
	if err != nil {
		t.Fatal(err)
	}
	return e, tok, p
}

func imageChunk(t *testing.T, e *env, token string, p *model.PersonalImage, query string, data []byte) (int, []byte) {
	t.Helper()
	req, err := http.NewRequest(http.MethodPut, e.public.URL+personalAPI+"/"+p.ID.String()+"/chunks?"+query, bytes.NewReader(data))
	if err != nil {
		t.Fatal(err)
	}
	digest := sha256.Sum256(data)
	req.Header.Set("Coder-Session-Token", token)
	req.Header.Set("Idempotency-Key", p.ID.String()+":"+req.URL.Query().Get("offset"))
	req.Header.Set("Content-Type", "application/octet-stream")
	req.Header.Set("X-Chunk-SHA256", hex.EncodeToString(digest[:]))
	resp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatal(err)
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(resp.Body)
	if err != nil {
		t.Fatal(err)
	}
	return resp.StatusCode, raw
}

func TestPersonalConditionalCancel(t *testing.T) {
	for _, query := range []string{"?expected_status=uploading", ""} {
		e, tok, p := personalUpload(t, 10)
		endpoint := personalAPI + "/" + p.ID.String() + "/revoke"
		for _, invalid := range []string{"", "pending", "uploading&expected_status=uploading"} {
			code, _ := e.userDo(t, http.MethodPost, endpoint+"?expected_status="+invalid, tok, map[string]any{})
			if code != http.StatusConflict {
				t.Fatalf("unexpected status for invalid condition %q: %d", invalid, code)
			}
		}
		code, response := e.userDo(t, http.MethodPost, endpoint+query, tok, map[string]any{})
		if code != http.StatusOK || !strings.Contains(string(response), `"status":"revoked"`) {
			t.Fatalf("valid cancellation %q: %d %s", query, code, response)
		}
	}
}

func TestPersonalUploadOffsetAndReplay(t *testing.T) {
	ctx := context.Background()
	e, tok, p := personalUpload(t, artifact.ChunkBytes+3)
	data := make([]byte, artifact.ChunkBytes)
	hash := fmt.Sprintf("%x", sha256.Sum256(data))
	lastHash := fmt.Sprintf("%x", sha256.Sum256([]byte("end")))
	var puts, reads atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch r.Method {
		case http.MethodPut:
			puts.Add(1)
			if _, err := io.Copy(io.Discard, r.Body); err != nil {
				t.Error(err)
			}
			// The previous PUT response never arrived. Another tab already
			// sent the final chunk and this is the replay of the first.
			json.NewEncoder(w).Encode(map[string]int64{"offset": p.SizeBytes})
		case http.MethodGet:
			reads.Add(1)
			json.NewEncoder(w).Encode(artifact.Receipt{ID: p.ID, SizeBytes: p.SizeBytes, Offset: p.SizeBytes,
				Status: "uploading", ChunkHashes: []string{hash, lastHash}})
		default:
			http.NotFound(w, r)
		}
	}))
	defer srv.Close()
	e.srv.ImageStorage.URL = srv.URL
	for _, query := range []string{"", "offset=00", "offset=+1", "offset=-0", "offset=8388608.5", "offset=8388608extra",
		"offset=8388608&offset=0", "offset=8388609", "offset=8388611", "offset=9223372036854775807"} {
		if code, body := imageChunk(t, e, tok, p, query, []byte("end")); code < 400 || code >= 500 {
			t.Fatalf("%s: %d %s", query, code, body)
		}
	}
	if puts.Load() != 0 {
		t.Fatal("malformed offset reached storage")
	}
	for i := 0; i < 2; i++ {
		code, body := imageChunk(t, e, tok, p, "offset=0", data)
		var result struct {
			Offset int64 `json:"offset"`
		}
		if code != 200 || json.Unmarshal(body, &result) != nil || result.Offset != p.SizeBytes {
			t.Fatalf("chunk replay: %d %s", code, body)
		}
	}
	if reads.Load() != 1 || puts.Load() != 1 {
		t.Fatalf("unexpected GET/PUT count %d/%d", reads.Load(), puts.Load())
	}
	if ok, err := e.st.AppendImageChunk(ctx, p, 0, artifact.ChunkBytes, hash, e.now); err != nil || ok {
		t.Fatalf("late local response overwrote second tab: %t %v", ok, err)
	}
	after, err := e.st.GetPersonalImage(ctx, p.ID)
	if err != nil || after.Offset != p.SizeBytes || len(after.ChunkHashes) != 2 || after.ChunkHashes[0] != hash || after.ChunkHashes[1] != lastHash {
		t.Fatalf("lost resume evidence: %v %v", after, err)
	}
}

func TestPersonalStaticRetryKeepsBytes(t *testing.T) {
	for _, lostResponse := range []bool{true, false} {
		t.Run(fmt.Sprintf("lost-reply-%t", lostResponse), func(t *testing.T) {
			ctx := context.Background()
			e, tok, p := personalUpload(t, 5)
			hash := strings.Repeat("d", 64)
			failed := artifact.Receipt{ID: p.ID, SizeBytes: 5, Offset: 5, Status: "failed", Reason: "read failed", ChunkHashes: []string{hash}}
			if _, err := e.st.RecordArtifact(ctx, p, failed, e.now); err != nil {
				t.Fatal(err)
			}
			var retries atomic.Int32
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				receipt := failed
				switch r.Method {
				case http.MethodGet:
					if lostResponse {
						receipt.Status, receipt.Reason = "checking", ""
					}
				case http.MethodPost:
					if !strings.HasSuffix(r.URL.Path, "/retry") {
						t.Error("unexpected store action")
					}
					retries.Add(1)
					receipt.Status, receipt.Reason = "checking", ""
				default:
					t.Error("unexpected store method")
				}
				receipt.ChunkHashes = nil
				json.NewEncoder(w).Encode(receipt)
			}))
			defer srv.Close()
			e.srv.ImageStorage.URL = srv.URL
			path := personalAPI + "/" + p.ID.String() + "/retry"
			code, raw := e.userDo(t, http.MethodPost, path, tok, map[string]any{})
			if code != 200 || !strings.Contains(string(raw), `"status":"checking"`) || !strings.Contains(string(raw), `"offset":5`) {
				t.Fatalf("retry: %d %s", code, raw)
			}
			if (lostResponse && retries.Load() != 0) || (!lostResponse && retries.Load() != 1) {
				t.Fatal("duplicate retry")
			}
			row, err := e.st.GetPersonalImage(ctx, p.ID)
			if err != nil || row.Offset != 5 || row.Reason != "" || len(row.ChunkHashes) != 1 || row.ChunkHashes[0] != hash {
				t.Fatalf("upload must survive a static retry: %v %v", row, err)
			}
		})
	}
}

func TestPersonalUploadRecoversAtSameOffset(t *testing.T) {
	e, tok, p := personalUpload(t, 3)
	var attempts atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if _, err := io.Copy(io.Discard, r.Body); err != nil {
			t.Error(err)
		}
		if attempts.Add(1) == 1 {
			w.WriteHeader(http.StatusServiceUnavailable)
			return
		}
		json.NewEncoder(w).Encode(map[string]int64{"offset": 3})
	}))
	defer srv.Close()
	e.srv.ImageStorage.URL = srv.URL
	send := func(data string, want int) {
		t.Helper()
		if status, _ := imageChunk(t, e, tok, p, "offset=0", []byte(data)); status != want {
			t.Fatalf("status=%d want=%d storage requests=%d", status, want, attempts.Load())
		}
	}
	send("abc", http.StatusServiceUnavailable)
	send("abc", http.StatusOK)
	send("abc", http.StatusOK)
	send("xyz", http.StatusConflict)
	e.srv.PersonalImagesEnabled = false
	send("abc", http.StatusForbidden)
	var generic int
	if err := e.st.Pool().QueryRow(t.Context(), "SELECT count(*) FROM idempotency_keys").Scan(&generic); err != nil || generic != 0 || attempts.Load() != 2 {
		t.Fatalf("upload replay bypassed verified chunks: stored=%d attempts=%d err=%v", generic, attempts.Load(), err)
	}
}

func TestPersonalCompletionResumesAfterFailure(t *testing.T) {
	e, tok, p := personalUpload(t, 3)
	hash := fmt.Sprintf("%x", sha256.Sum256([]byte("abc")))
	if ok, err := e.st.AppendImageChunk(t.Context(), p, 0, 3, hash, e.now); err != nil || !ok {
		t.Fatal("seed final chunk", err)
	}
	var attempts atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if attempts.Add(1) == 1 {
			w.WriteHeader(http.StatusServiceUnavailable)
			return
		}
		json.NewEncoder(w).Encode(artifact.Receipt{ID: p.ID, SizeBytes: 3, Offset: 3, Status: "checking"})
	}))
	defer srv.Close()
	e.srv.ImageStorage.URL = srv.URL
	for _, want := range []int{http.StatusServiceUnavailable, http.StatusOK, http.StatusOK} {
		req, err := http.NewRequest(http.MethodPost, e.public.URL+personalAPI+"/"+p.ID.String()+"/complete", nil)
		if err != nil {
			t.Fatal(err)
		}
		req.Header.Set("Coder-Session-Token", tok)
		req.Header.Set("Idempotency-Key", "complete-"+p.ID.String())
		res, err := http.DefaultClient.Do(req)
		if err != nil {
			t.Fatal(err)
		}
		_, _ = io.Copy(io.Discard, res.Body)
		res.Body.Close()
		if res.StatusCode != want {
			t.Fatalf("complete: %d want %d, attempts %d", res.StatusCode, want, attempts.Load())
		}
	}
	if attempts.Load() != 2 {
		t.Fatal("repeated completion triggered a new check")
	}
}
