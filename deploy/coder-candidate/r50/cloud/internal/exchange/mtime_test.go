package exchange

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestMetadataOpenDoesNotStageOrReplaceContent(t *testing.T) {
	fs, root := testFS(t)
	ctx := stateContext("PROPPATCH", 0, nil, 1)
	target := filepath.Join(root, "keep.py")
	if err := os.WriteFile(target, []byte("keep"), 0600); err != nil {
		t.Fatal(err)
	}
	for _, flags := range []int{os.O_RDWR, os.O_WRONLY, os.O_CREATE | os.O_WRONLY, os.O_APPEND | os.O_WRONLY} {
		if f, err := fs.OpenFile(ctx, "/keep.py", flags, 0600); err == nil {
			f.Close()
			t.Fatalf("non-replacing open with flags %#x accepted", flags)
		}
	}
	if got, err := os.ReadFile(target); err != nil || string(got) != "keep" {
		t.Fatalf("content changed: %v", err)
	}
	entries, err := os.ReadDir(root)
	if err != nil || len(entries) != 1 {
		t.Fatalf("temporary files left behind: %v", err)
	}
}

// The Nextcloud web client sends X-OC-Mtime. Files External translates this
// into a separate DAV:lastmodified property update after publishing the bytes.
func TestTimestampRequestKeepsUploadedFile(t *testing.T) {
	server := healthServer(t, true)
	path := server.Prefix() + "/train.py"
	request := func(method, body string) *httptest.ResponseRecorder {
		r := httptest.NewRequest(method, path, strings.NewReader(body))
		r.SetBasicAuth("nc-1", "token-two")
		if method == "PROPPATCH" {
			r.Header.Set("Content-Type", "application/xml")
		}
		w := httptest.NewRecorder()
		server.Handler().ServeHTTP(w, r)
		return w
	}
	const code = "print('hello')\n"
	if w := request("PUT", code); w.Code != http.StatusCreated {
		t.Fatalf("PUT: %d", w.Code)
	}
	initial := request("GET", "")
	if initial.Body.String() != code {
		t.Fatal("invalid initial content")
	}
	patch := request("PROPPATCH", `<?xml version="1.0"?>
        <d:propertyupdate xmlns:d="DAV:"><d:set><d:prop>
        <d:lastmodified>1700000000</d:lastmodified>
        </d:prop></d:set></d:propertyupdate>`)
	after := request("GET", "")
	if after.Code != http.StatusOK || after.Body.String() != code || after.Header().Get("ETag") != initial.Header().Get("ETag") {
		t.Fatalf("PROPPATCH %d changed content or ETag, got %d bytes instead of %d", patch.Code, after.Body.Len(), len(code))
	}
	if patch.Code != http.StatusNotImplemented {
		t.Fatalf("expected explicit unsupported timestamp, got %d", patch.Code)
	}
	if w := request("PUT", ""); w.Code != http.StatusCreated && w.Code != http.StatusNoContent {
		t.Fatalf("empty PUT: %d", w.Code)
	}
	if w := request("GET", ""); w.Code != http.StatusOK || w.Body.Len() != 0 {
		t.Fatal("intentional empty PUT must publish")
	}
}
