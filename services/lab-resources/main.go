package main

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"log/slog"
	"net/http"
	"os"
	"strconv"
	"strings"
	"time"
)

func loadConfig() (config, error) {
	cfg := config{
		listen:            envOr("LAB_RESOURCES_LISTEN", "127.0.0.1:18710"),
		readToken:         os.Getenv("LAB_RESOURCES_READ_TOKEN"),
		roleLabel:         envOr("LAB_RESOURCES_ROLE_LABEL", "lab.example/role"),
		gpuModelLabel:     envOr("LAB_RESOURCES_GPU_MODEL_LABEL", "lab.example/gpu-model"),
		gpuPoolLabel:      envOr("LAB_RESOURCES_GPU_POOL_LABEL", "lab.example/gpu-pool"),
		telemetryNS:       envOr("LAB_RESOURCES_TELEMETRY_NAMESPACE", "lab-resources"),
		workspaceSelector: map[string]string{},
		standardModels:    modelSet(os.Getenv("LAB_RESOURCES_STANDARD_MODELS")),
		premiumModels:     modelSet(os.Getenv("LAB_RESOURCES_PREMIUM_MODELS")),
		permissionLabels:  map[string]string{},
	}
	selector, err := parseSelector(envOr("LAB_RESOURCES_WORKSPACE_SELECTOR", "lab.example/role=compute"))
	if err != nil {
		return cfg, err
	}
	cfg.workspaceSelector = selector
	for key, value := range map[string]string{"role": cfg.roleLabel, "gpu model": cfg.gpuModelLabel, "gpu pool": cfg.gpuPoolLabel} {
		if value == "" || len(value) > 253 {
			return cfg, errString("LAB_RESOURCES " + key + " label must be a valid label key")
		}
	}
	if len(cfg.standardModels)+len(cfg.premiumModels) > 200 {
		return cfg, errString("too many GPU models")
	}
	for node, value := range cfg.permissionLabels {
		if node == "" || value == "" || len(value) > 40 {
			return cfg, errString("permission labels must map non-empty node names to 1..40 character values")
		}
	}
	if len(cfg.readToken) < 24 {
		return cfg, errString("LAB_RESOURCES_READ_TOKEN must be at least 24 characters")
	}
	window, err := strconv.Atoi(envOr("LAB_RESOURCES_FRESH_SECONDS", "120"))
	if err != nil || window < 10 || window > 3600 {
		return cfg, errString("LAB_RESOURCES_FRESH_SECONDS out of range")
	}
	cfg.freshWindow = time.Duration(window) * time.Second
	timeout, err := strconv.Atoi(envOr("LAB_RESOURCES_TIMEOUT_SECONDS", "8"))
	if err != nil || timeout < 1 || timeout > 60 {
		return cfg, errString("LAB_RESOURCES_TIMEOUT_SECONDS out of range")
	}
	cfg.timeout = time.Duration(timeout) * time.Second
	if raw := os.Getenv("LAB_RESOURCES_PERMISSION_LABELS"); raw != "" {
		if err := json.Unmarshal([]byte(raw), &cfg.permissionLabels); err != nil {
			return cfg, errString("LAB_RESOURCES_PERMISSION_LABELS must be a JSON object")
		}
		if len(cfg.permissionLabels) > 200 {
			return cfg, errString("too many permission labels")
		}
	}
	return cfg, nil
}

type errString string

func (e errString) Error() string { return string(e) }

func envOr(key, fallback string) string {
	if value := strings.TrimSpace(os.Getenv(key)); value != "" {
		return value
	}
	return fallback
}

func modelSet(raw string) map[string]bool {
	result := map[string]bool{}
	for _, part := range strings.Split(raw, ",") {
		if value := strings.TrimSpace(part); value != "" {
			result[value] = true
		}
	}
	return result
}

func authorized(request *http.Request, token string) bool {
	header := request.Header.Get("Authorization")
	if !strings.HasPrefix(header, "Bearer ") {
		return false
	}
	return subtle.ConstantTimeCompare([]byte(strings.TrimSpace(strings.TrimPrefix(header, "Bearer "))), []byte(token)) == 1
}

func handler(kube *kubeClient, cfg config, logger *slog.Logger) http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("GET /healthz", func(w http.ResponseWriter, _ *http.Request) {
		writeJSON(w, http.StatusOK, map[string]string{"status": "ok"})
	})
	mux.HandleFunc("GET /internal/v1/resources/snapshot", func(w http.ResponseWriter, r *http.Request) {
		if !authorized(r, cfg.readToken) {
			writeJSON(w, http.StatusForbidden, map[string]any{"error": map[string]string{
				"code": "ACCESS_DENIED", "message": "a read credential is required"}})
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), cfg.timeout)
		defer cancel()
		snapshot, err := buildSnapshot(ctx, kube, cfg, time.Now().UTC())
		if err != nil {
			logger.Error("inventory unavailable", "error", err.Error())
			writeJSON(w, http.StatusServiceUnavailable, map[string]any{"error": map[string]string{
				"code": "STORAGE_UNAVAILABLE", "message": "node inventory is unavailable"}})
			return
		}
		// Older Policy binaries reject unknown fields during rolling upgrades.
		if r.Header.Get("X-Lab-GPU-Details") != "1" {
			for _, n := range snapshot.Nodes {
				for i := range n.GPUDevices {
					n.GPUDevices[i].Details = nil
				}
			}
		}
		writeJSON(w, http.StatusOK, snapshot)
	})
	return mux
}

func writeJSON(w http.ResponseWriter, status int, value any) {
	body, err := json.Marshal(value)
	if err != nil {
		http.Error(w, "encoding failed", http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_, _ = w.Write(append(body, '\n'))
}

func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	cfg, err := loadConfig()
	if err != nil {
		logger.Error("configuration", "error", err.Error())
		os.Exit(1)
	}
	kube, err := newKubeClient(envOr("KUBERNETES_API", "https://kubernetes.default.svc"),
		envOr("KUBERNETES_TOKEN_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/token"),
		envOr("KUBERNETES_CA_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"), cfg.timeout)
	if err != nil {
		logger.Error("kubernetes client", "error", err.Error())
		os.Exit(1)
	}
	server := &http.Server{Addr: cfg.listen, Handler: handler(kube, cfg, logger),
		ReadHeaderTimeout: 5 * time.Second}
	logger.Info("lab-resources listening", "addr", cfg.listen)
	if err := server.ListenAndServe(); err != nil {
		logger.Error("server", "error", err.Error())
		os.Exit(1)
	}
}
