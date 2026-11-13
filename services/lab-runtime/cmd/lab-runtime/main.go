// Command lab-runtime projects per-user namespaces, quotas and network policy
// into Kubernetes and enforces the workspace admission contract.
//
// It runs as a single binary with two roles so a pilot can run either one:
//
//	lab-runtime --mode=all
//	lab-runtime --mode=controller
//	lab-runtime --mode=admission
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"strings"
	"sync/atomic"
	"syscall"
	"time"

	"lab.example.org/lab-runtime/internal/admission"
	"lab.example.org/lab-runtime/internal/controller"
	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/desired"
	"lab.example.org/lab-runtime/internal/kube"
)

func main() {
	if err := run(); err != nil {
		slog.Error("lab-runtime failed", "error", err)
		os.Exit(1)
	}
}

type config struct {
	mode          string
	listen        string
	tlsCert       string
	tlsKey        string
	stateFile     string
	stateURL      string
	stateToken    string
	decisionURL   string
	decisionToken string
	reportURL     string
	interval      time.Duration
	timeout       time.Duration

	namespace            string
	serviceAccount       string
	provisionerNamespace string
	provisionerSA        string
	provisionerRole      string

	allowHumanAdmins bool
	debug            bool
}

func run() error {
	cfg := parseFlags()
	level := slog.LevelInfo
	if cfg.debug {
		level = slog.LevelDebug
	}
	logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: level}))
	slog.SetDefault(logger)

	ctx, stop := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer stop()

	client, err := kube.InCluster()
	if err != nil {
		return err
	}

	source, err := buildSource(cfg, client)
	if err != nil {
		return err
	}

	var lastReconcile atomic.Int64

	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte("ok"))
	})

	switch cfg.mode {
	case "controller":
		if err := startController(ctx, cfg, logger, client, source, &lastReconcile); err != nil {
			return err
		}
	case "admission":
		handler, err := buildAdmission(cfg, client)
		if err != nil {
			return err
		}
		mux.Handle("/validate", handler)
		mux.Handle("/stats", handler)
		mux.Handle("/metrics", handler)
		mux.HandleFunc("/readyz", func(w http.ResponseWriter, r *http.Request) {
			probeCtx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
			defer cancel()
			if err := handler.Ready(probeCtx); err != nil {
				http.Error(w, err.Error(), http.StatusServiceUnavailable)
				return
			}
			_, _ = w.Write([]byte("ok"))
		})
	case "all":
		if err := startController(ctx, cfg, logger, client, source, &lastReconcile); err != nil {
			return err
		}
		handler, err := buildAdmission(cfg, client)
		if err != nil {
			return err
		}
		mux.Handle("/validate", handler)
		mux.Handle("/stats", handler)
		mux.Handle("/metrics", handler)
		mux.HandleFunc("/readyz", func(w http.ResponseWriter, r *http.Request) {
			probeCtx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
			defer cancel()
			if err := handler.Ready(probeCtx); err != nil {
				http.Error(w, err.Error(), http.StatusServiceUnavailable)
				return
			}
			if last := lastReconcile.Load(); last > 0 && time.Since(time.Unix(last, 0)) > 3*cfg.interval {
				http.Error(w, "controller has not reconciled recently", http.StatusServiceUnavailable)
				return
			}
			_, _ = w.Write([]byte("ok"))
		})
	default:
		return fmt.Errorf("unknown mode %q", cfg.mode)
	}

	srv := &http.Server{
		Addr:              cfg.listen,
		Handler:           mux,
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      15 * time.Second,
		IdleTimeout:       60 * time.Second,
	}
	errCh := make(chan error, 1)
	go func() {
		logger.Info("listening", "addr", cfg.listen, "mode", cfg.mode)
		if cfg.tlsCert != "" && cfg.tlsKey != "" {
			errCh <- srv.ListenAndServeTLS(cfg.tlsCert, cfg.tlsKey)
			return
		}
		errCh <- srv.ListenAndServe()
	}()

	select {
	case err := <-errCh:
		if err != nil && !errors.Is(err, http.ErrServerClosed) {
			return err
		}
		return nil
	case <-ctx.Done():
	}
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	return srv.Shutdown(shutdownCtx)
}

func startController(ctx context.Context, cfg config, logger *slog.Logger, client *kube.Client, source desired.Source, lastReconcile *atomic.Int64) error {
	ctrl := &controller.Controller{
		Client:   client,
		Source:   source,
		Interval: cfg.interval,
		Logger:   logger,
	}
	if cfg.reportURL != "" {
		ctrl.Reporter = statusReporter(cfg.reportURL, cfg.decisionToken)
	}
	wrapped := &timestamping{Controller: ctrl, last: lastReconcile}
	go func() {
		if err := wrapped.Run(ctx); err != nil && !errors.Is(err, context.Canceled) {
			logger.Error("controller stopped", "error", err)
		}
	}()
	return nil
}

// timestamping records the last successful reconcile for readiness.
type timestamping struct {
	*controller.Controller
	last *atomic.Int64
}

func (t *timestamping) Run(ctx context.Context) error {
	// Reconcile through the embedded controller so a successful pass can be
	// observed by the readiness probe.
	ticker := time.NewTicker(t.Interval)
	defer ticker.Stop()
	for {
		statuses, err := t.Reconcile(ctx)
		if err != nil {
			t.Logger.Error("reconcile failed", "error", err)
		} else {
			t.last.Store(time.Now().Unix())
			t.Logger.Info("reconcile complete", "users", len(statuses))
		}
		if t.Reporter != nil && len(statuses) > 0 {
			if err := t.Reporter(ctx, statuses); err != nil {
				t.Logger.Warn("report status failed", "error", err)
			}
		}
		select {
		case <-ctx.Done():
			return ctx.Err()
		case <-ticker.C:
		}
	}
}

func buildAdmission(cfg config, client *kube.Client) (*admission.Handler, error) {
	provider, err := buildDecisionProvider(cfg)
	if err != nil {
		return nil, err
	}
	return &admission.Handler{
		Client:                    client,
		Decisions:                 provider,
		Timeout:                   cfg.timeout,
		NamespaceTTL:              10 * time.Second,
		Namespace:                 cfg.namespace,
		ServiceAccount:            cfg.serviceAccount,
		ProvisionerNamespace:      cfg.provisionerNamespace,
		ProvisionerServiceAccount: cfg.provisionerSA,
		AllowHumanAdmins:          cfg.allowHumanAdmins,
	}, nil
}

func buildDecisionProvider(cfg config) (decision.Provider, error) {
	if cfg.decisionURL != "" {
		return decision.HTTPProvider{
			BaseURL: cfg.decisionURL,
			Token:   cfg.decisionToken,
			Client:  &http.Client{Timeout: cfg.timeout},
		}, nil
	}
	if os.Getenv("LAB_RUNTIME_FIXTURE_ALLOW") == "1" {
		// Local tests only: a fixed allow verdict, clearly labelled by Name().
		return decision.StaticProvider{Verdict: decision.Decision{Allow: true, Reason: "fixture"}}, nil
	}
	return nil, fmt.Errorf("no decision backend: set --decision-url or LAB_RUNTIME_FIXTURE_ALLOW=1 for an isolated test")
}

func buildSource(cfg config, client *kube.Client) (desired.Source, error) {
	switch {
	case cfg.stateFile != "":
		return desired.FileSource{Path: cfg.stateFile}, nil
	case cfg.stateURL != "":
		return desired.HTTPSource{URL: cfg.stateURL, Token: cfg.stateToken, Client: &http.Client{Timeout: 10 * time.Second}}, nil
	}
	_ = client
	return nil, fmt.Errorf("no desired state source: set --state-file or --state-url")
}

func statusReporter(url, token string) func(ctx context.Context, statuses []controller.Status) error {
	client := &http.Client{Timeout: 10 * time.Second}
	return func(ctx context.Context, statuses []controller.Status) error {
		body, err := json.Marshal(map[string]any{
			"api_version": "lab.internal/v1",
			"kind":        "NamespaceStatusReport",
			"statuses":    statuses,
			"reported_at": time.Now().UTC().Format(time.RFC3339),
		})
		if err != nil {
			return err
		}
		req, err := http.NewRequestWithContext(ctx, http.MethodPost, strings.TrimSuffix(url, "/")+"/internal/v1/runtime/namespaces", strings.NewReader(string(body)))
		if err != nil {
			return err
		}
		req.Header.Set("Content-Type", "application/json")
		if token != "" {
			req.Header.Set("Authorization", "Bearer "+token)
		}
		resp, err := client.Do(req)
		if err != nil {
			return err
		}
		defer resp.Body.Close()
		if resp.StatusCode < 200 || resp.StatusCode >= 300 {
			return fmt.Errorf("status report rejected: %s", resp.Status)
		}
		return nil
	}
}

func parseFlags() config {
	var cfg config
	flag.StringVar(&cfg.mode, "mode", "all", "role: all, controller or admission")
	flag.StringVar(&cfg.listen, "listen", ":9443", "listen address")
	flag.StringVar(&cfg.tlsCert, "tls-cert", "", "TLS certificate for the webhook")
	flag.StringVar(&cfg.tlsKey, "tls-key", "", "TLS key for the webhook")
	flag.StringVar(&cfg.stateFile, "state-file", "", "path to the desired state snapshot")
	flag.StringVar(&cfg.stateURL, "state-url", "", "URL of the desired state snapshot")
	flag.StringVar(&cfg.stateToken, "state-token", "", "bearer token for the snapshot endpoint")
	flag.StringVar(&cfg.decisionURL, "decision-url", "", "base URL of the policy backend")
	flag.StringVar(&cfg.decisionToken, "decision-token", "", "bearer token for the policy backend")
	flag.StringVar(&cfg.reportURL, "report-url", "", "base URL to report namespace status")
	flag.DurationVar(&cfg.interval, "interval", 30*time.Second, "reconcile interval")
	flag.DurationVar(&cfg.timeout, "timeout", 4*time.Second, "admission decision timeout")
	flag.StringVar(&cfg.namespace, "namespace", "lab-runtime-system", "webhook namespace")
	flag.StringVar(&cfg.serviceAccount, "service-account", "lab-runtime", "webhook service account")
	flag.StringVar(&cfg.provisionerNamespace, "provisioner-namespace", "lab-coder-pilot", "Coder provisioner namespace")
	flag.StringVar(&cfg.provisionerSA, "provisioner-service-account", "coder", "Coder provisioner service account")
	flag.BoolVar(&cfg.allowHumanAdmins, "allow-human-admins", false, "allow cluster administrators to create workloads in workspace namespaces")
	flag.BoolVar(&cfg.debug, "debug", false, "debug logging")
	flag.Parse()
	if cfg.interval <= 0 {
		cfg.interval = 30 * time.Second
	}
	return cfg
}
