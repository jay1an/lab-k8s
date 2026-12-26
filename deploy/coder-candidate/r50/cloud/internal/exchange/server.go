package exchange

import (
	"context"
	"errors"
	"io"
	"net/http"
	"strings"

	"golang.org/x/net/webdav"
)

type Server struct {
	auth    *AuthManager
	fs      *SecureFS
	prefix  string
	handler *webdav.Handler
	views   []*webdav.Handler
}

func validServer(auth *AuthManager, prefix string) bool {
	return auth != nil && strings.HasPrefix(prefix, "/") && !strings.HasSuffix(prefix, "/")
}

func NewServer(auth *AuthManager, fs *SecureFS, prefix string) (*Server, error) {
	if !validServer(auth, prefix) || fs == nil {
		return nil, errors.New("auth manager and filesystem are required")
	}
	return &Server{
		auth:   auth,
		fs:     fs,
		prefix: prefix,
		handler: &webdav.Handler{
			Prefix:     prefix,
			FileSystem: fs,
			LockSystem: webdav.NewMemLS(),
		},
	}, nil
}

// NewProjectServer has no exchange handler or disk. The only DAV routes
// are the same filtered projects and read-only results used by combined mode.
func NewProjectServer(auth *AuthManager, home, prefix string) (*Server, error) {
	if !validServer(auth, prefix) || home == "" {
		return nil, errors.New("private Home and owner prefix are required")
	}
	s := &Server{auth: auth, prefix: prefix}
	s.EnableHome(home)
	return s, nil
}

func (s *Server) Prefix() string { return s.prefix }

// EnableHome is called once, before serving. Home paths are siblings of
// the exchange prefix so no new name can shadow a user's exchange file.
func (s *Server) EnableHome(home string) {
	for _, suffix := range []string{"-projects", "-runs"} {
		s.views = append(s.views, &webdav.Handler{
			Prefix:     s.prefix + suffix,
			FileSystem: homeView{home: home, results: suffix == "-runs"},
			LockSystem: webdav.NewMemLS(),
		})
	}
}

func (s *Server) route(path string) *webdav.Handler {
	if path == s.prefix || strings.HasPrefix(path, s.prefix+"/") {
		return s.handler
	}
	for _, view := range s.views {
		if path == view.Prefix || strings.HasPrefix(path, view.Prefix+"/") {
			return view
		}
	}
	return nil
}

func serveHome(w http.ResponseWriter, r *http.Request, h *webdav.Handler) {
	view := h.FileSystem.(homeView)
	if _, err := view.components(strings.TrimPrefix(r.URL.Path, h.Prefix)); err != nil {
		http.NotFound(w, r)
		return
	}
	allow := "OPTIONS, GET, HEAD, PROPFIND"
	if !view.results {
		allow += ", MKCOL, PUT"
	}
	w.Header().Set("Allow", allow)
	w.Header().Set("Cache-Control", "private, no-store")
	switch r.Method {
	case "OPTIONS":
		w.Header().Set("DAV", "1")
		w.WriteHeader(http.StatusOK)
		return
	case "PROPFIND":
		// A client must explicitly walk each directory it wants to browse.
		if r.Header.Get("Depth") == "" {
			r.Header.Set("Depth", "1")
		}
		if r.Header.Get("Depth") != "0" && r.Header.Get("Depth") != "1" {
			http.Error(w, "invalid depth", http.StatusForbidden)
			return
		}
	case "GET", "HEAD":
	case "MKCOL", "PUT":
		if view.results {
			http.Error(w, "read only", http.StatusForbidden)
			return
		}
	default:
		http.Error(w, "unsupported operation", http.StatusMethodNotAllowed)
		return
	}
	h.ServeHTTP(w, r)
}

func (s *Server) Handler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("X-Content-Type-Options", "nosniff")
		if r.URL.Path == "/livez" || r.URL.Path == "/readyz" {
			if r.Method != http.MethodGet && r.Method != http.MethodHead {
				w.WriteHeader(http.StatusMethodNotAllowed)
				return
			}
			if r.URL.Path == "/readyz" {
				if err := s.auth.Ready(); err != nil {
					http.Error(w, "exchange not ready", http.StatusServiceUnavailable)
					return
				}
			}
			w.Header().Set("Content-Type", "text/plain; charset=utf-8")
			if r.Method == http.MethodGet {
				_, _ = io.WriteString(w, "ok\n")
			}
			return
		}
		if r.URL.Path == "/healthz" {
			if r.Method != http.MethodGet && r.Method != http.MethodHead {
				w.WriteHeader(http.StatusMethodNotAllowed)
				return
			}
			if _, err := s.auth.Current(); err != nil {
				http.Error(w, "exchange disabled", http.StatusServiceUnavailable)
				return
			}
			w.Header().Set("Content-Type", "text/plain; charset=utf-8")
			if r.Method == http.MethodGet {
				_, _ = io.WriteString(w, "ok\n")
			}
			return
		}
		handler := s.route(r.URL.Path)
		if handler == nil {
			http.Error(w, "not found", http.StatusNotFound)
			return
		}
		username, password, ok := r.BasicAuth()
		if !ok {
			w.Header().Set("WWW-Authenticate", `Basic realm="我的实验文件"`)
			http.Error(w, "authentication required", http.StatusUnauthorized)
			return
		}
		cfg, err := s.auth.Verify(username, password)
		if err != nil {
			w.Header().Set("WWW-Authenticate", `Basic realm="我的实验文件"`)
			if errors.Is(err, ErrAuthUnavailable) {
				http.Error(w, "exchange authentication unavailable", http.StatusServiceUnavailable)
				return
			}
			http.Error(w, "authentication failed", http.StatusUnauthorized)
			return
		}
		// Exchange stores file content, not WebDAV dead properties. Returning
		// 501 lets Nextcloud keep a client mtime in its cache without treating
		// an unsupported property as an unavailable volume. Authenticate first.
		if r.Method == "PROPPATCH" {
			http.Error(w, "property updates not supported", http.StatusNotImplemented)
			return
		}
		state := &requestState{
			generation:    cfg.Generation,
			method:        r.Method,
			contentLength: r.ContentLength,
			ctx:           r.Context(),
			auth:          s.auth,
		}
		r = r.WithContext(context.WithValue(r.Context(), requestStateKey{}, state))
		if r.Body != nil {
			r.Body = &guardedBody{
				ReadCloser: r.Body,
				state:      state,
			}
		}
		if handler != s.handler {
			serveHome(w, r, handler)
			return
		}
		handler.ServeHTTP(w, r)
	})
}

type guardedBody struct {
	io.ReadCloser
	state *requestState
}

func (g *guardedBody) Read(p []byte) (int, error) {
	if g.state.auth != nil && !g.state.auth.GenerationCurrent(g.state.generation) {
		err := ErrUploadRevoked
		g.state.setReadError(err)
		return 0, err
	}
	n, err := g.ReadCloser.Read(p)
	if err != nil {
		g.state.setReadError(err)
	}
	return n, err
}
