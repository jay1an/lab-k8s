// Command lab-runtime projects per-user namespaces, quotas and network policy
// into Kubernetes and enforces the workspace admission contract.
//
// Two roles, runnable together or separately:
//
//	lab-runtime --mode=all
//	lab-runtime --mode=controller
//	lab-runtime --mode=admission
package main

import (
	"context"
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
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/policy"
)

func main() {
	if err := run(); err != nil {
		slog.Error("lab-runtime failed", "error", err)
		os.Exit(1)
	}
}

type config struct {
	mode       string
	listen     string
	tlsCert    string
	tlsKey     string
	interval   time.Duration
	timeout    time.Duration
	namespace  string
	serviceAcc string

	provisionerNamespace string
	provisionerSA        string
	coderNamespace       string
	coderPort            int

	policyURL     string
	policySecret  string
	policyService string
	userFile      string
	statusURL     string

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

	secret, err := loadSecret(cfg.policySecret)
	if err != nil {
		return err
	}
	policyClient := policy.New(cfg.policyURL, secret, cfg.policyService)
	policyClient.Prefix = envOr("LAB_POLICY_PREFIX", policy.DefaultPrefix)

	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte("ok"))
	})

	var lastReconcile atomic.Int64
	ctrl := &controller.Controller{
		Client:    client,
		Policy:    policyClient,
		Directory: controller.FileDirectory{Path: cfg.userFile},
		Interval:  cfg.interval,
		StatusURL: cfg.statusURL,
		Logger:    logger,
	}

	switch cfg.mode {
	case "controller", "all":
		if cfg.userFile == "" {
			return fmt.Errorf("--user-file is required for the controller: W2 v1.0 has no bulk user list")
		}
		go func() {
			for {
				if _, err := ctrl.Reconcile(ctx); err != nil && !errors.Is(err, context.Canceled) {
					logger.Error("reconcile failed", "error", err)
				} else {
					lastReconcile.Store(time.Now().Unix())
				}
				select {
				case <-ctx.Done():
					return
				case <-time.After(cfg.interval):
				}
			}
		}()
	}
	switch cfg.mode {
	case "admission", "all":
		handler := &admission.Handler{
			Client:                    client,
			Decisions:                 decision.PolicyDecider{Reader: policyClient},
			Timeout:                   cfg.timeout,
			NamespaceTTL:              5 * time.Second,
			Namespace:                 cfg.namespace,
			ServiceAccount:            cfg.serviceAcc,
			ProvisionerNamespace:      cfg.provisionerNamespace,
			ProvisionerServiceAccount: cfg.provisionerSA,
			AllowHumanAdmins:          cfg.allowHumanAdmins,
		}
		mux.Handle("/validate", handler)
		mux.Handle("/stats", handler)
		mux.Handle("/metrics", handler)
		mux.HandleFunc("/readyz", func(w http.ResponseWriter, r *http.Request) {
			probe, cancel := context.WithTimeout(r.Context(), 3*time.Second)
			defer cancel()
			if err := handler.Ready(probe); err != nil {
				http.Error(w, err.Error(), http.StatusServiceUnavailable)
				return
			}
			if cfg.mode == "all" {
				if last := lastReconcile.Load(); last > 0 && time.Since(time.Unix(last, 0)) > 3*cfg.interval {
					http.Error(w, "controller has not reconciled recently", http.StatusServiceUnavailable)
					return
				}
			}
			_, _ = w.Write([]byte("ok"))
		})
	default:
		if cfg.mode != "controller" {
			return fmt.Errorf("unknown mode %q", cfg.mode)
		}
		mux.HandleFunc("/readyz", func(w http.ResponseWriter, r *http.Request) {
			probe, cancel := context.WithTimeout(r.Context(), 3*time.Second)
			defer cancel()
			if err := ctrl.Ready(probe); err != nil {
				http.Error(w, err.Error(), http.StatusServiceUnavailable)
				return
			}
			_, _ = w.Write([]byte("ok"))
		})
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

func loadSecret(path string) ([]byte, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("read policy secret: %w", err)
	}
	secret := []byte(strings.TrimSpace(string(raw)))
	if len(secret) < 32 {
		return nil, fmt.Errorf("policy secret must be at least 32 bytes")
	}
	return secret, nil
}

func envOr(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func parseFlags() config {
	var cfg config
	flag.StringVar(&cfg.mode, "mode", "all", "role: all, controller or admission")
	flag.StringVar(&cfg.listen, "listen", ":9443", "listen address")
	flag.StringVar(&cfg.tlsCert, "tls-cert", "", "TLS certificate for the webhook")
	flag.StringVar(&cfg.tlsKey, "tls-key", "", "TLS key for the webhook")
	flag.DurationVar(&cfg.interval, "interval", 30*time.Second, "reconcile interval")
	flag.DurationVar(&cfg.timeout, "timeout", 4*time.Second, "admission decision timeout")
	flag.StringVar(&cfg.namespace, "namespace", "lab-runtime-system", "webhook namespace")
	flag.StringVar(&cfg.serviceAcc, "service-account", "lab-runtime", "webhook service account")
	flag.StringVar(&cfg.provisionerNamespace, "provisioner-namespace", envOr("LAB_PROVISIONER_NAMESPACE", "lab-coder-pilot"), "Coder provisioner namespace")
	flag.StringVar(&cfg.provisionerSA, "provisioner-service-account", envOr("LAB_PROVISIONER_SERVICE_ACCOUNT", "coder"), "Coder provisioner service account")
	flag.StringVar(&cfg.policyURL, "policy-url", envOr("LAB_POLICY_URL", ""), "policy service base URL")
	flag.StringVar(&cfg.policySecret, "policy-secret-file", envOr("LAB_POLICY_SECRET_FILE", ""), "file holding the shared HMAC secret")
	flag.StringVar(&cfg.policyService, "policy-service", envOr("LAB_POLICY_SERVICE", "lab-runtime"), "service identity sent to the policy service")
	flag.StringVar(&cfg.userFile, "user-file", envOr("LAB_RUNTIME_USER_FILE", ""), "bootstrap list of Coder user UUIDs")
	flag.StringVar(&cfg.statusURL, "namespace-status-url", "", "v1.1 NamespaceReady endpoint (disabled by default)")
	flag.BoolVar(&cfg.allowHumanAdmins, "allow-human-admins", false, "allow cluster administrators to create workloads in workspace namespaces")
	flag.BoolVar(&cfg.debug, "debug", false, "debug logging")
	flag.Parse()
	if cfg.interval <= 0 {
		cfg.interval = 30 * time.Second
	}
	return cfg
}
