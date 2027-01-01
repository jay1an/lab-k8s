// Command lab-runtime projects per-user namespaces, quotas and network policy
// into Kubernetes and enforces the workspace admission contract.
//
// Two roles, runnable together or separately:
//
//	lab-runtime --mode=all
//	lab-runtime --mode=controller
//	lab-runtime --mode=admission
//	lab-runtime --mode=expiry   # isolated expiry pilot loop; no controller/admission
//
// The controller is a single writer: replicas elect a leader through a Lease.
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
	"slices"
	"strings"
	"sync"
	"syscall"
	"time"

	"lab.example.org/lab-runtime/internal/admission"
	"lab.example.org/lab-runtime/internal/controller"
	"lab.example.org/lab-runtime/internal/decision"
	"lab.example.org/lab-runtime/internal/expiry"
	"lab.example.org/lab-runtime/internal/homebackup"
	"lab.example.org/lab-runtime/internal/kube"
	"lab.example.org/lab-runtime/internal/leader"
	"lab.example.org/lab-runtime/internal/offboard"
	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/training"
)

func main() {
	if err := run(); err != nil {
		slog.Error("lab-runtime failed", "error", err)
		os.Exit(1)
	}
}

type config struct {
	trainingOwners  string
	homeGraceOwners string
	mode            string
	listen          string
	tlsCert         string
	tlsKey          string
	interval        time.Duration
	timeout         time.Duration
	namespace       string
	serviceAcc      string

	provisionerNamespace string
	provisionerSA        string

	policyURL   string
	policyToken string

	leaseName                          string
	leaseDuration                      time.Duration
	identity                           string
	pilotOwners                        string
	ssdStorageClass                    string
	storagePolicyURL                   string
	storageTokenFile                   string
	homeBackupObserveEnable            bool
	homeBackupObserveDaily             bool
	homeBackupObserveOwners            string
	homeBackupObserveInterval          time.Duration
	workerID                           string
	longhornNamespace                  string
	homeInitImage                      string
	workspacePublicGateway             string
	exchangePublisherNamespace         string
	exchangePublisherServiceAccount    string
	exchangeDAVPublisherNamespace      string
	exchangeDAVPublisherServiceAccount string
	exchangeBootstrapImage             string
	exchangeDAVImage                   string
	exchangeProvisionerNamespace       string
	exchangeProvisionerServiceAccount  string
	exchangeOffboardEnabled            bool
	exchangeOffboardOwner              string
	exchangeOffboardStorageID          string
	exchangeOffboardCoderURL           string
	exchangeOffboardCoderTokenFile     string

	expiryStopEnabled bool
	expiryInterval    time.Duration
	coderExpiryURL    string
	coderExpiryToken  string
	expiryOwners      string
	expiryWorkspaces  string
	expiryBuilds      string

	allowHumanAdmins bool
	debug            bool
}

func run() error {
	cfg := parseFlags()
	workspaceWeb := os.Getenv("LAB_RUNTIME_WORKSPACE_WEB")
	if workspaceWeb != "" && workspaceWeb != "true" && workspaceWeb != "false" {
		return errors.New("LAB_RUNTIME_WORKSPACE_WEB must be true or false")
	}
	managedStudents := os.Getenv("LAB_RUNTIME_MANAGED_STUDENTS")
	if managedStudents != "" && managedStudents != "true" && managedStudents != "false" {
		return errors.New("LAB_RUNTIME_MANAGED_STUDENTS must be true or false")
	}
	if managedStudents == "true" && (len(splitOwners(cfg.pilotOwners)) == 0 || cfg.homeInitImage == "" || cfg.storagePolicyURL == "") {
		return errors.New("student enrollment requires a scoped controller with a configured Home initializer and storage service")
	}
	trainingOwners := splitOwners(cfg.trainingOwners)
	graceOwners := splitOwners(cfg.homeGraceOwners)
	for i, owner := range graceOwners {
		if !training.ValidID(owner) || slices.Contains(graceOwners[:i], owner) || !slices.Contains(splitOwners(cfg.pilotOwners), owner) {
			return errors.New("home grace scope must contain distinct managed owner IDs")
		}
	}
	for i, id := range trainingOwners {
		if !training.ValidID(id) || slices.Contains(trainingOwners[:i], id) || !slices.Contains(splitOwners(cfg.pilotOwners), id) {
			return errors.New("training scope must contain distinct managed owner IDs")
		}
	}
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
	token, err := loadToken(cfg.policyToken)
	if err != nil {
		return err
	}
	policyClient := policy.New(cfg.policyURL, token)
	if cfg.mode == "expiry" {
		return runExpiryOnly(ctx, cfg, policyClient, client, logger)
	}

	storageURL := cfg.storagePolicyURL
	if storageURL == "" {
		storageURL = cfg.policyURL
	}
	var storageClient *policy.Client
	if cfg.storageTokenFile != "" {
		storageToken, err := loadToken(cfg.storageTokenFile)
		if err != nil {
			return fmt.Errorf("load storage token: %w", err)
		}
		storageClient = policy.New(storageURL, storageToken)
	}

	var observer *homebackup.Loop
	if cfg.homeBackupObserveEnable {
		owners, err := homeBackupObserverConfig(cfg, storageClient)
		if err != nil {
			return err
		}
		reporter := homebackup.HTTPReporter{BaseURL: storageClient.BaseURL, Token: storageClient.Token}
		collector := &homebackup.Collector{
			Reader:            client,
			Reporter:          reporter,
			LonghornNamespace: cfg.longhornNamespace,
		}
		observer = &homebackup.Loop{ObserveDaily: cfg.homeBackupObserveDaily, ManagedStudents: managedStudents == "true",
			Scanner: collector, Source: policyClient, Owners: owners,
			Locations: &homebackup.LocationCollector{Reader: client, Reporter: reporter, LonghornNamespace: cfg.longhornNamespace},
			Interval:  cfg.homeBackupObserveInterval, OnError: func(err error) {
				logger.Warn("home storage observation failed", "error", err)
			}}
	}

	var offboardExecutor *offboard.Executor
	if cfg.exchangeOffboardEnabled {
		if cfg.mode != "controller" && cfg.mode != "all" {
			return errors.New("exchange offboarding is only available in controller/all mode")
		}
		offboardToken, err := loadToken(cfg.exchangeOffboardCoderTokenFile)
		if err != nil {
			return fmt.Errorf("load exchange offboard Coder write token: %w", err)
		}
		offboardExecutor = &offboard.Executor{
			Policy: policyClient, Kube: client, Coder: expiry.NewCoderClient(cfg.exchangeOffboardCoderURL, offboardToken),
			Store:   &offboard.ConfigMapStore{Client: client, Namespace: cfg.namespace, Name: "lab-runtime-exchange-offboard"},
			Enabled: true, OwnerID: cfg.exchangeOffboardOwner, StorageID: cfg.exchangeOffboardStorageID,
			Identity: cfg.identity, Logger: logger,
		}
		if err := offboardExecutor.Validate(); err != nil {
			return fmt.Errorf("exchange offboard configuration: %w", err)
		}
	}

	var expiryProcessor *expiry.Processor
	if cfg.expiryStopEnabled {
		writeToken, err := loadToken(cfg.coderExpiryToken)
		if err != nil {
			return fmt.Errorf("load Coder expiry write token: %w", err)
		}
		scope := expiry.NewScope(splitOwners(cfg.expiryOwners), splitOwners(cfg.expiryWorkspaces), splitOwners(cfg.expiryBuilds))
		if len(scope.OwnerIDs) == 0 && len(scope.WorkspaceIDs) == 0 && len(scope.BuildIDs) == 0 {
			return errors.New("expiry stopping is enabled without an owner/workspace/build scope")
		}
		expiryProcessor = &expiry.Processor{
			Source:   expiry.NewHTTPCandidateSource(cfg.policyURL, token),
			Coder:    expiry.NewCoderClient(cfg.coderExpiryURL, writeToken),
			Verifier: expiry.NewHTTPVerifier(cfg.policyURL, token),
			Observer: &expiry.KubeObserver{Client: client},
			Scope:    scope,
			Enabled:  true,
			Now:      time.Now,
		}
	}

	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte("ok"))
	})

	ctrl := &controller.Controller{
		TrainingOwners:         trainingOwners,
		HomeGraceOwners:        graceOwners,
		Client:                 client,
		Policy:                 policyClient,
		Store:                  controller.ConfigMapStore{Client: client, Namespace: cfg.namespace, Name: "lab-runtime-state"},
		Interval:               cfg.interval,
		Namespace:              cfg.namespace,
		Logger:                 logger,
		PilotOwners:            splitOwners(cfg.pilotOwners),
		ManagedStudents:        managedStudents == "true",
		WorkspaceWeb:           workspaceWeb == "true",
		SSDStorageClass:        cfg.ssdStorageClass,
		StoragePolicy:          storageClient,
		WorkerID:               cfg.workerID,
		LonghornNamespace:      cfg.longhornNamespace,
		HomeInitImage:          cfg.homeInitImage,
		WorkspacePublicGateway: cfg.workspacePublicGateway,
		ExchangeDAVImage:       cfg.exchangeDAVImage,
		ExchangeOffboard:       offboardExecutor,
	}

	if err := registerServices(mux, cfg, client, token, ctrl); err != nil {
		return err
	}
	if cfg.mode == "controller" || cfg.mode == "all" {
		elector := &leader.Elector{
			Client:        client,
			Namespace:     cfg.namespace,
			Name:          cfg.leaseName,
			Identity:      cfg.identity,
			LeaseDuration: cfg.leaseDuration,
			RenewInterval: cfg.leaseDuration / 3,
			Logger:        logger,
		}
		runLeader := func(leaderCtx context.Context) error {
			run := ctrl.Run
			if len(trainingOwners) > 0 || ctrl.ManagedStudents {
				tasks := &training.Controller{Kube: client, API: policyClient, Owners: trainingOwners, PilotOwners: ctrl.PilotOwners, ManagedStudents: ctrl.ManagedStudents, Logger: logger}
				run = func(ctx context.Context) error {
					child, cancel := context.WithCancel(ctx)
					done := make(chan struct{})
					go func() { defer close(done); tasks.Run(child) }()
					err := ctrl.Run(child)
					cancel()
					<-done
					return err
				}
			}
			return runLeaderLoops(leaderCtx, observer, expiryProcessor, cfg.expiryInterval, logger, run)
		}
		go func() {
			if err := elector.Run(ctx, runLeader); err != nil && !errors.Is(err, context.Canceled) {
				logger.Error("controller stopped", "error", err)
			}
		}()
	}

	server := &http.Server{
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
			errCh <- server.ListenAndServeTLS(cfg.tlsCert, cfg.tlsKey)
			return
		}
		errCh <- server.ListenAndServe()
	}()

	select {
	case err := <-errCh:
		if err != nil && !errors.Is(err, http.ErrServerClosed) {
			return err
		}
		return nil
	case <-ctx.Done():
	}
	shutdown, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	return server.Shutdown(shutdown)
}

// runLeaderLoops ties optional observer/expiry work to one lease callback. The
// controller starts immediately; loops run beside it, and all are cancelled
// before the callback returns so a re-acquired lease cannot create a second
// observer alongside an old one.
func runLeaderLoops(leaderCtx context.Context, observer *homebackup.Loop, expiryProcessor *expiry.Processor, expiryInterval time.Duration, logger *slog.Logger, run func(context.Context) error) error {
	runCtx, cancel := context.WithCancel(leaderCtx)
	var wg sync.WaitGroup
	if observer != nil {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if err := observer.Run(runCtx); err != nil && !errors.Is(err, context.Canceled) {
				logger.Error("home backup observation stopped", "error", err)
			}
		}()
	}
	if expiryProcessor != nil {
		wg.Add(1)
		go func() {
			defer wg.Done()
			expiryLoop(runCtx, expiryProcessor, expiryInterval, logger)
		}()
	}
	err := run(leaderCtx)
	cancel()
	wg.Wait()
	return err
}

// homeBackupObserverConfig validates the opt-in observation scope and storage
// identity. Disabled observation has no requirements and starts no requests.
func homeBackupObserverConfig(cfg config, storageClient *policy.Client) ([]string, error) {
	if !cfg.homeBackupObserveEnable {
		return nil, nil
	}
	if cfg.mode != "controller" && cfg.mode != "all" {
		return nil, errors.New("Home backup observation is only available in controller/all mode")
	}
	if cfg.storagePolicyURL == "" || cfg.storageTokenFile == "" || storageClient == nil {
		return nil, errors.New("Home backup observation requires storage policy URL and storage token")
	}
	owners := splitOwners(cfg.homeBackupObserveOwners)
	if len(owners) == 0 {
		return nil, errors.New("Home backup observation requires an owner UUID scope")
	}
	if cfg.homeBackupObserveInterval <= 0 {
		return nil, errors.New("Home backup observation interval must be positive")
	}
	return owners, nil
}

// runExpiryOnly is the isolated pilot process. It never starts the shared
// controller, admission webhook or leader election. All three scope dimensions
// and a dedicated Coder write token are mandatory.
func runExpiryOnly(ctx context.Context, cfg config, policyClient *policy.Client, client *kube.Client, logger *slog.Logger) error {
	if !cfg.expiryStopEnabled {
		return errors.New("expiry mode requires --expiry-stop-enabled=true")
	}
	scope := expiry.NewScope(splitOwners(cfg.expiryOwners), splitOwners(cfg.expiryWorkspaces), splitOwners(cfg.expiryBuilds))
	if len(scope.OwnerIDs) == 0 || len(scope.WorkspaceIDs) == 0 || len(scope.BuildIDs) == 0 {
		return errors.New("expiry pilot requires owner, workspace and current build scopes")
	}
	writeToken, err := loadToken(cfg.coderExpiryToken)
	if err != nil {
		return fmt.Errorf("load Coder expiry write token: %w", err)
	}
	p := &expiry.Processor{
		Source:   expiry.NewHTTPCandidateSource(cfg.policyURL, tokenFor(policyClient)),
		Coder:    expiry.NewCoderClient(cfg.coderExpiryURL, writeToken),
		Verifier: expiry.NewHTTPVerifier(cfg.policyURL, tokenFor(policyClient)),
		Observer: &expiry.KubeObserver{Client: client},
		Scope:    scope,
		Enabled:  true,
		Now:      time.Now,
	}
	logger.Info("expiry pilot loop starting", "owners", len(scope.OwnerIDs), "workspaces", len(scope.WorkspaceIDs), "builds", len(scope.BuildIDs))
	expiryLoop(ctx, p, cfg.expiryInterval, logger)
	return nil
}

func tokenFor(c *policy.Client) string { return c.Token }

// registerServices wires both roles in all mode. Keep routing separate from
// leader startup so the deployed mode can be checked without a real cluster.
// splitOwners turns the comma separated pilot allowlist into a slice; an empty
// value keeps the legacy behaviour (all desired users).
func splitOwners(value string) []string {
	var owners []string
	for _, part := range strings.Split(value, ",") {
		part = strings.TrimSpace(part)
		if part != "" {
			owners = append(owners, part)
		}
	}
	return owners
}

func registerServices(mux *http.ServeMux, cfg config, client *kube.Client, token string, ctrl *controller.Controller) error {
	if cfg.mode != "all" && cfg.mode != "controller" && cfg.mode != "admission" {
		return fmt.Errorf("unknown mode %q", cfg.mode)
	}
	var handler *admission.Handler
	if cfg.mode == "all" || cfg.mode == "admission" {
		handler = &admission.Handler{
			ManagedStudents: ctrl != nil && ctrl.ManagedStudents,
			TrainingOwners:  splitOwners(cfg.trainingOwners), TrainingPolicy: policy.New(cfg.policyURL, token),
			HomeGraceOwners: splitOwners(cfg.homeGraceOwners),
			Client:          client, HomeInitImage: cfg.homeInitImage, Decisions: decision.StrictProvider{Inner: decision.HTTPProvider{BaseURL: cfg.policyURL, Token: token}},
			Timeout: cfg.timeout, NamespaceTTL: 5 * time.Second, Namespace: cfg.namespace,
			ServiceAccount: cfg.serviceAcc, ProvisionerNamespace: cfg.provisionerNamespace,
			ProvisionerServiceAccount: cfg.provisionerSA, AllowHumanAdmins: cfg.allowHumanAdmins,
			ExchangePublisherNamespace:         cfg.exchangePublisherNamespace,
			ExchangePublisherServiceAccount:    cfg.exchangePublisherServiceAccount,
			ExchangeDAVPublisherNamespace:      cfg.exchangeDAVPublisherNamespace,
			ExchangeDAVPublisherServiceAccount: cfg.exchangeDAVPublisherServiceAccount,
			ExchangeBootstrapImage:             cfg.exchangeBootstrapImage,
			ExchangeDAVImage:                   cfg.exchangeDAVImage,
			ExchangeProvisionerNamespace:       cfg.exchangeProvisionerNamespace,
			ExchangeProvisionerServiceAccount:  cfg.exchangeProvisionerServiceAccount,
		}
		mux.Handle("/validate", handler)
		mux.Handle("/stats", handler)
		mux.Handle("/metrics", handler)
	}
	mux.HandleFunc("/readyz", func(w http.ResponseWriter, r *http.Request) {
		ctx, cancel := context.WithTimeout(r.Context(), 3*time.Second)
		defer cancel()
		if cfg.mode == "all" || cfg.mode == "controller" {
			if err := ctrl.Ready(ctx); err != nil {
				http.Error(w, err.Error(), http.StatusServiceUnavailable)
				return
			}
		}
		if handler != nil {
			if err := handler.Ready(ctx); err != nil {
				http.Error(w, err.Error(), http.StatusServiceUnavailable)
				return
			}
		}
		_, _ = w.Write([]byte("ok"))
	})
	return nil
}

// loadToken reads the runtime role bearer token. It is mounted from a Secret
// and never logged.
func loadToken(path string) (string, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return "", fmt.Errorf("read policy token: %w", err)
	}
	token := strings.TrimSpace(string(raw))
	if len(token) < 16 {
		return "", fmt.Errorf("policy token is too short")
	}
	return token, nil
}

func envOr(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}

func expiryLoop(ctx context.Context, p *expiry.Processor, interval time.Duration, logger *slog.Logger) {
	if interval <= 0 {
		interval = 30 * time.Second
	}
	ticker := time.NewTicker(interval)
	defer ticker.Stop()
	for {
		statuses, err := p.Reconcile(ctx)
		if err != nil && !errors.Is(err, expiry.ErrDisabled) && !errors.Is(err, context.Canceled) {
			logger.Warn("expiry reconcile failed", "error", err)
		}
		for _, status := range statuses {
			logger.Info("expiry candidate", "workspace", status.WorkspaceID, "build", status.BuildID,
				"state", status.State, "stop_build", status.StopBuildID, "error", status.Error)
		}
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
		}
	}
}

func parseFlags() config {
	var cfg config
	flag.StringVar(&cfg.mode, "mode", "all", "role: all, controller or admission")
	flag.StringVar(&cfg.listen, "listen", ":9443", "listen address")
	flag.StringVar(&cfg.tlsCert, "tls-cert", "", "TLS certificate for the webhook")
	flag.StringVar(&cfg.tlsKey, "tls-key", "", "TLS key for the webhook")
	flag.DurationVar(&cfg.interval, "interval", 30*time.Second, "reconcile interval")
	flag.DurationVar(&cfg.timeout, "timeout", 4*time.Second, "admission decision timeout")
	flag.StringVar(&cfg.namespace, "namespace", envOr("LAB_RUNTIME_NAMESPACE", "lab-runtime-system"), "controller namespace")
	flag.StringVar(&cfg.serviceAcc, "service-account", envOr("LAB_RUNTIME_SERVICE_ACCOUNT", "lab-runtime"), "webhook service account")
	flag.StringVar(&cfg.provisionerNamespace, "provisioner-namespace", envOr("LAB_PROVISIONER_NAMESPACE", "lab-coder-official"), "Coder provisioner namespace")
	flag.StringVar(&cfg.provisionerSA, "provisioner-service-account", envOr("LAB_PROVISIONER_SERVICE_ACCOUNT", "coder"), "Coder provisioner service account")
	flag.StringVar(&cfg.policyURL, "policy-url", envOr("LAB_POLICY_INTERNAL_URL", ""), "policy internal listener base URL")
	flag.StringVar(&cfg.policyToken, "policy-token-file", envOr("LAB_POLICY_TOKEN_FILE", ""), "file holding the runtime role bearer token")
	flag.StringVar(&cfg.leaseName, "lease-name", "lab-runtime", "leader election lease name")
	flag.DurationVar(&cfg.leaseDuration, "lease-duration", 30*time.Second, "leader lease duration")
	flag.StringVar(&cfg.identity, "identity", envOr("POD_NAME", ""), "leader identity")
	flag.StringVar(&cfg.storagePolicyURL, "storage-policy-url", envOr("LAB_STORAGE_POLICY_URL", ""), "storage-role policy URL for Home tasks")
	flag.StringVar(&cfg.storageTokenFile, "storage-token-file", envOr("LAB_STORAGE_TOKEN_FILE", ""), "file holding the storage role bearer token")
	flag.StringVar(&cfg.workerID, "worker-id", envOr("POD_NAME", ""), "storage task worker id")
	flag.StringVar(&cfg.longhornNamespace, "longhorn-namespace", envOr("LONGHORN_NAMESPACE", "longhorn-system"), "Longhorn CR namespace")
	flag.StringVar(&cfg.homeInitImage, "home-init-image", envOr("LAB_HOME_INIT_IMAGE", ""), "controlled Home initialization image")
	flag.StringVar(&cfg.workspacePublicGateway, "workspace-public-gateway", envOr("LAB_WORKSPACE_PUBLIC_GATEWAY", ""), "single public Coder gateway IPv4 for workspace egress")
	flag.StringVar(&cfg.exchangePublisherNamespace, "exchange-publisher-namespace", envOr("LAB_EXCHANGE_PUBLISHER_NAMESPACE", ""), "trusted service-account namespace for exchange volume/DAV publishing")
	flag.StringVar(&cfg.exchangePublisherServiceAccount, "exchange-publisher-service-account", envOr("LAB_EXCHANGE_PUBLISHER_SERVICE_ACCOUNT", ""), "trusted service-account name for exchange bootstrap/claim publishing")
	flag.StringVar(&cfg.exchangeDAVPublisherNamespace, "exchange-dav-publisher-namespace", envOr("LAB_EXCHANGE_DAV_PUBLISHER_NAMESPACE", ""), "trusted service-account namespace for independent exchange DAV publishing")
	flag.StringVar(&cfg.exchangeDAVPublisherServiceAccount, "exchange-dav-publisher-service-account", envOr("LAB_EXCHANGE_DAV_PUBLISHER_SERVICE_ACCOUNT", ""), "trusted service-account name for independent exchange DAV publishing")
	flag.StringVar(&cfg.exchangeBootstrapImage, "exchange-bootstrap-image", envOr("LAB_EXCHANGE_BOOTSTRAP_IMAGE", ""), "only allowed controlled exchange bootstrap image")
	flag.StringVar(&cfg.exchangeDAVImage, "exchange-dav-image", envOr("LAB_EXCHANGE_DAV_IMAGE", ""), "only allowed controlled exchange DAV image")
	flag.StringVar(&cfg.exchangeProvisionerNamespace, "exchange-provisioner-namespace", envOr("LAB_EXCHANGE_PROVISIONER_NAMESPACE", ""), "exact Longhorn CSI provisioner namespace")
	flag.StringVar(&cfg.exchangeProvisionerServiceAccount, "exchange-provisioner-service-account", envOr("LAB_EXCHANGE_PROVISIONER_SERVICE_ACCOUNT", ""), "exact Longhorn CSI provisioner service account")
	flag.BoolVar(&cfg.exchangeOffboardEnabled, "exchange-offboard-enabled", envOr("LAB_EXCHANGE_OFFBOARD_ENABLED", "") == "1", "enable the default-off single-account exchange revocation executor")
	flag.StringVar(&cfg.exchangeOffboardOwner, "exchange-offboard-owner", envOr("LAB_EXCHANGE_OFFBOARD_OWNER", ""), "single trusted Coder owner UUID for exchange offboarding")
	flag.StringVar(&cfg.exchangeOffboardStorageID, "exchange-offboard-storage-id", envOr("LAB_EXCHANGE_OFFBOARD_STORAGE_ID", ""), "single trusted exchange storage_id for offboarding")
	flag.StringVar(&cfg.exchangeOffboardCoderURL, "exchange-offboard-coder-url", envOr("LAB_EXCHANGE_OFFBOARD_CODER_URL", ""), "Coder base URL for the dedicated offboard write client")
	flag.StringVar(&cfg.exchangeOffboardCoderTokenFile, "exchange-offboard-coder-token-file", envOr("LAB_EXCHANGE_OFFBOARD_CODER_TOKEN_FILE", ""), "file holding the dedicated Coder offboard write token")
	flag.StringVar(&cfg.ssdStorageClass, "ssd-storage-class", envOr("LAB_RUNTIME_SSD_STORAGE_CLASS", ""),
		"StorageClass rendered into new SSD PV/PVC objects (empty keeps the legacy static class)")
	flag.StringVar(&cfg.trainingOwners, "training-owners", envOr("LAB_RUNTIME_TRAINING_OWNERS", ""), "batch training owner UUIDs, disabled when empty")
	flag.StringVar(&cfg.homeGraceOwners, "home-grace-owners", envOr("LAB_RUNTIME_HOME_GRACE_OWNERS", ""), "retain CSI briefly on workspace stop for managed owners, disabled when empty")
	flag.StringVar(&cfg.pilotOwners, "pilot-owners", envOr("LAB_RUNTIME_PILOT_OWNERS", ""),
		"comma separated Coder user ids the controller and admission manage (empty keeps legacy all-users)")
	flag.BoolVar(&cfg.expiryStopEnabled, "expiry-stop-enabled", envOr("LAB_RUNTIME_EXPIRY_STOP_ENABLED", "") == "1", "enable automatic stop of expired extra-GPU leases (trial only)")
	flag.DurationVar(&cfg.expiryInterval, "expiry-interval", 30*time.Second, "expired-lease reconcile interval")
	flag.StringVar(&cfg.coderExpiryURL, "coder-expiry-url", envOr("LAB_CODER_INTERNAL_URL", ""), "Coder base URL for the expiry stop writer")
	flag.StringVar(&cfg.coderExpiryToken, "coder-expiry-token-file", envOr("LAB_CODER_EXPIRY_TOKEN_FILE", ""), "file holding the Coder write token; read tokens must remain read-only")
	flag.StringVar(&cfg.expiryOwners, "expiry-owners", envOr("LAB_RUNTIME_EXPIRY_OWNERS", ""), "comma separated owner UUIDs allowed to be stopped by the expiry loop")
	flag.StringVar(&cfg.expiryWorkspaces, "expiry-workspaces", envOr("LAB_RUNTIME_EXPIRY_WORKSPACES", ""), "comma separated workspace UUIDs allowed to be stopped by the expiry loop")
	flag.StringVar(&cfg.expiryBuilds, "expiry-builds", envOr("LAB_RUNTIME_EXPIRY_BUILDS", ""), "comma separated current build UUIDs allowed to be stopped by the expiry loop")
	flag.BoolVar(&cfg.homeBackupObserveDaily, "home-backup-observe-daily", envOr("LAB_HOME_BACKUP_OBSERVE_DAILY", "") == "1", "include platform daily Home snapshots when no per-owner schedule is enabled")
	flag.BoolVar(&cfg.homeBackupObserveEnable, "home-backup-observe-enabled", envOr("LAB_HOME_BACKUP_OBSERVE_ENABLED", "") == "1", "enable read-only periodic observation of scheduled Home backups (trial only)")
	flag.StringVar(&cfg.homeBackupObserveOwners, "home-backup-observe-owners", envOr("LAB_HOME_BACKUP_OBSERVE_OWNERS", ""), "comma separated owner UUIDs observed by the scheduled-backup loop")
	flag.DurationVar(&cfg.homeBackupObserveInterval, "home-backup-observe-interval", 5*time.Minute, "scheduled-backup observation interval")
	flag.BoolVar(&cfg.allowHumanAdmins, "allow-human-admins", false, "allow cluster administrators to create workloads in workspace namespaces")
	flag.BoolVar(&cfg.debug, "debug", false, "debug logging")
	flag.Parse()
	if cfg.interval <= 0 {
		cfg.interval = 30 * time.Second
	}
	if cfg.leaseDuration <= 0 {
		cfg.leaseDuration = 30 * time.Second
	}
	return cfg
}
