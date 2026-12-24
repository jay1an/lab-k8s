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
}

func NewServer(auth *AuthManager, fs *SecureFS, prefix string) (*Server, error) {
	if auth == nil || fs == nil {
		return nil, errors.New("auth manager and filesystem are required")
	}
	if !strings.HasPrefix(prefix, "/") || strings.HasSuffix(prefix, "/") {
		return nil, errors.New("invalid exchange URL prefix")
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

func (s *Server) Prefix() string { return s.prefix }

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
		if r.URL.Path != s.prefix && !strings.HasPrefix(r.URL.Path, s.prefix+"/") {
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
		s.handler.ServeHTTP(w, r)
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
