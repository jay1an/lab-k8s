// Command lab-policy serves the public platform API and the internal service
// API on separate listeners.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log/slog"
	"net/http"
	"net/url"
	"os"
	"os/signal"
	"strconv"
	"strings"
	"syscall"
	"time"

	"github.com/google/uuid"

	"lab.internal/lab-policy/internal/artifact"
	"lab.internal/lab-policy/internal/coder"
	"lab.internal/lab-policy/internal/coderaccess"
	"lab.internal/lab-policy/internal/httpapi"
	"lab.internal/lab-policy/internal/members"
	"lab.internal/lab-policy/internal/resources"
	"lab.internal/lab-policy/internal/store"
)

func main() {
	logger := slog.New(slog.NewJSONHandler(os.Stdout, &slog.HandlerOptions{Level: slog.LevelInfo}))
	if err := run(logger); err != nil {
		logger.Error("fatal", "err", err)
		os.Exit(1)
	}
}

func run(logger *slog.Logger) error {
	dsn := os.Getenv("LAB_POLICY_DATABASE_URL")
	if dsn == "" {
		return errors.New("LAB_POLICY_DATABASE_URL is required")
	}
	coderURL := os.Getenv("LAB_POLICY_CODER_URL")
	if coderURL == "" {
		return errors.New("LAB_POLICY_CODER_URL is required")
	}
	coderToken := os.Getenv("LAB_POLICY_CODER_TOKEN")
	if coderToken == "" {
		return errors.New("LAB_POLICY_CODER_TOKEN is required")
	}
	serviceTokens := strings.TrimSpace(os.Getenv("LAB_POLICY_SERVICE_TOKENS"))
	if token := strings.TrimSpace(os.Getenv("LAB_POLICY_PERSONAL_IMAGE_W1_TOKEN")); token != "" {
		serviceTokens = strings.TrimSpace(serviceTokens + ",personal-image-w1:" + token)
	}
	if token := strings.TrimSpace(os.Getenv("LAB_POLICY_STUDENT_SYNC_TOKEN")); token != "" {
		serviceTokens = strings.TrimSpace(serviceTokens + ",student-sync:" + token)
	}
	tokens, err := parseTokens(serviceTokens,
		os.Getenv("LAB_POLICY_RUNTIME_TOKEN"), os.Getenv("LAB_POLICY_STORAGE_TOKEN"),
		os.Getenv("LAB_POLICY_PROVISIONER_TOKEN"))
	if err != nil {
		return err
	}
	publicAddr := envOr("LAB_POLICY_PUBLIC_LISTEN", "127.0.0.1:8099")
	internalAddr := envOr("LAB_POLICY_INTERNAL_LISTEN", "127.0.0.1:8100")
	if publicAddr == internalAddr {
		return errors.New("public and internal listeners must differ")
	}

	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer cancel()

	st, err := store.Open(ctx, dsn)
	if err != nil {
		return err
	}
	defer st.Close()

	if id := strings.TrimSpace(os.Getenv("LAB_POLICY_BOOTSTRAP_ADMIN")); id != "" {
		uid, err := uuid.Parse(id)
		if err != nil {
			return errors.New("LAB_POLICY_BOOTSTRAP_ADMIN must be a UUID")
		}
		if err := st.BootstrapAdmin(ctx, uid, "bootstrap-admin"); err != nil {
			return err
		}
		logger.Info("bootstrapped platform administrator", "coder_user_id", uid)
	}

	csrfKey := []byte(os.Getenv("LAB_POLICY_CSRF_KEY"))
	if len(csrfKey) < 32 {
		return errors.New("LAB_POLICY_CSRF_KEY must be at least 32 bytes")
	}
	var origins []string
	for _, o := range strings.Split(os.Getenv("LAB_POLICY_ALLOWED_ORIGINS"), ",") {
		if o = strings.TrimSpace(o); o != "" {
			origins = append(origins, o)
		}
	}

	var workspaceReader httpapi.WorkspaceAccessReader
	if accessRaw := os.Getenv("LAB_POLICY_CODER_ACCESS_URL"); accessRaw != "" {
		apiURL, err := url.Parse(coderURL)
		if err != nil || apiURL.Host == "" {
			return errors.New("LAB_POLICY_CODER_URL must be an absolute URL")
		}
		accessURL, err := url.Parse(accessRaw)
		if err != nil || accessURL.Host == "" {
			return errors.New("LAB_POLICY_CODER_ACCESS_URL must be an absolute URL")
		}
		appHost := os.Getenv("LAB_POLICY_CODER_APP_HOSTNAME")
		if appHost == "" {
			return errors.New("LAB_POLICY_CODER_APP_HOSTNAME is required with the access URL")
		}
		client, err := coderaccess.New(coderaccess.Config{
			APIBaseURL:  apiURL,
			AccessURL:   accessURL,
			AppHostname: appHost,
			Token:       coderToken,
			Timeout:     10 * time.Second,
		})
		if err != nil {
			return err
		}
		workspaceReader = client
	}

	var resourceReader httpapi.ResourceSnapshotReader
	if rawURL := os.Getenv("LAB_POLICY_RESOURCES_URL"); rawURL != "" {
		client, err := resources.New(rawURL, os.Getenv("LAB_POLICY_RESOURCES_TOKEN"))
		if err != nil {
			return err
		}
		resourceReader = client
	}

	pilotOwners, err := parsePilotOwners(os.Getenv("LAB_POLICY_PILOT_OWNERS"))
	if err != nil {
		return err
	}
	hasPilot := false
	for _, role := range tokens {
		if role == "pilot-expiry" {
			hasPilot = true
		}
	}
	if err := validatePilotScope(hasPilot, pilotOwners); err != nil {
		return err
	}
	approvedOfflineImages, err := parseApprovedOfflineImages(os.Getenv("LAB_POLICY_APPROVED_OFFLINE_IMAGES"))
	if err != nil {
		return err
	}
	publicClaims, err := parsePublicVolumeClaims(os.Getenv("LAB_PUBLIC_VOLUME_CLAIMS"))
	if err != nil {
		return err
	}
	personalImagesEnabled := false
	if raw, ok := os.LookupEnv("LAB_POLICY_PERSONAL_IMAGES_ENABLED"); ok && raw != "" {
		switch raw {
		case "true":
			personalImagesEnabled = true
		case "false":
		default:
			return errors.New("LAB_POLICY_PERSONAL_IMAGES_ENABLED must be strict true or false")
		}
	}
	trainingOwners, err := ownerSet("LAB_POLICY_TRAINING_OWNERS")
	if err != nil {
		return err
	}
	verificationOwners, err := ownerSet("LAB_POLICY_GPU_VERIFICATION_OWNERS")
	if err != nil {
		return err
	}
	personalPilot, err := personalImagePilot(os.LookupEnv("LAB_POLICY_PERSONAL_IMAGE_PILOT_OWNER"))
	if err != nil {
		return err
	}
	personalVersion, err := pilotVersion(personalPilot, os.LookupEnv)
	if err != nil {
		return err
	}
	trainingHardware := os.Getenv("LAB_POLICY_TRAINING_HARDWARE")
	if trainingHardware != "" && trainingHardware != "true" && trainingHardware != "false" {
		return errors.New("LAB_POLICY_TRAINING_HARDWARE must be true or false")
	}
	trainingExchange := os.Getenv("LAB_POLICY_TRAINING_EXCHANGE")
	enroll := os.Getenv("LAB_POLICY_STUDENT_ENROLLMENT")
	if enroll != "" && enroll != "true" && enroll != "false" {
		return errors.New("LAB_POLICY_STUDENT_ENROLLMENT must be true or false")
	}
	if trainingExchange != "" && trainingExchange != "true" && trainingExchange != "false" {
		return errors.New("LAB_POLICY_TRAINING_EXCHANGE must be true or false")
	}
	exchangeEnabled := false
	if raw, ok := os.LookupEnv("LAB_POLICY_EXCHANGE_ENABLED"); ok && raw != "" {
		switch raw {
		case "true":
			exchangeEnabled = true
		case "false":
		default:
			return errors.New("LAB_POLICY_EXCHANGE_ENABLED must be strict true or false")
		}
	}
	var directory *members.Directory
	if dir := os.Getenv("LAB_POLICY_MEMBER_DIRECTORY"); dir != "" {
		directory, err = members.Load(dir, os.Getenv("LAB_POLICY_MEMBER_TEST_ORIGIN"))
		if err != nil {
			return err
		}
	}
	pilot, limited := os.LookupEnv("LAB_POLICY_STUDENT_PILOT")
	if limited && (!members.ValidUsername(pilot) || directory == nil || strings.TrimSpace(os.Getenv("LAB_POLICY_STUDENT_SYNC_TOKEN")) == "") {
		return errors.New("invalid student pilot restriction")
	}
	if trainingHardware == "true" {
		if err := st.RegisterTrainingTypes(ctx); err != nil {
			return err
		}
	}
	srv := &httpapi.Server{
		StudentPilot:              pilot,
		Members:                   directory,
		Resources:                 resourceReader,
		Store:                     st,
		Coder:                     coder.New(coderURL, coderToken),
		Tokens:                    tokens,
		CSRFKey:                   csrfKey,
		AllowedOrigins:            origins,
		CoderNamespace:            envOr("LAB_POLICY_CODER_NAMESPACE", "lab-coder-official"),
		CoderService:              envOr("LAB_POLICY_CODER_SERVICE", "coder"),
		CoderServicePort:          envInt("LAB_POLICY_CODER_PORT", 8080),
		ProvisionerNamespace:      envOr("LAB_POLICY_PROVISIONER_NAMESPACE", "lab-coder-official"),
		ProvisionerSA:             envOr("LAB_POLICY_PROVISIONER_SA", "coder"),
		CoderAccessURL:            parseAccessURL(os.Getenv("LAB_POLICY_CODER_ACCESS_URL")),
		HomeBackupTarget:          os.Getenv("LAB_HOME_BACKUP_TARGET"),
		ApprovedOfflineImages:     approvedOfflineImages,
		PilotOwners:               pilotOwners,
		TrainingOwners:            trainingOwners,
		GPUVerificationOwners:     verificationOwners,
		TrainingExchange:          trainingExchange == "true",
		TrainingHardware:          trainingHardware == "true",
		StudentEnrollment:         enroll == "true",
		PublicVolumeClaims:        publicClaims,
		CoderAppHostname:          os.Getenv("LAB_POLICY_CODER_APP_HOSTNAME"),
		Workspaces:                workspaceReader,
		Logger:                    logger,
		ExchangeEnabled:           exchangeEnabled,
		WorkspaceImagesCatalog:    os.Getenv("LAB_POLICY_WORKSPACE_IMAGES_CATALOG"),
		PersonalImagesEnabled:     personalImagesEnabled,
		PersonalImagePilotOwner:   personalPilot,
		PersonalImagePilotVersion: personalVersion,
		ImageStorage:              artifact.Client{URL: strings.TrimSpace(os.Getenv("LAB_POLICY_PERSONAL_IMAGES_W3_URL")), Token: os.Getenv("LAB_POLICY_PERSONAL_IMAGES_W3_TOKEN")},
		PersonalImagesRegistries:  splitNonempty(os.Getenv("LAB_POLICY_PERSONAL_IMAGES_REGISTRIES")),
		PersonalImagesMaxBytes:    envInt64("LAB_POLICY_PERSONAL_IMAGES_MAX_BYTES", 2<<30),
	}

	if raw := os.Getenv("LAB_POLICY_SSD_SYNC_INTERVAL"); raw != "" {
		secs, err := strconv.Atoi(raw)
		if err != nil || secs < 0 {
			return errors.New("LAB_POLICY_SSD_SYNC_INTERVAL must be a non-negative integer")
		}
		srv.StartSSDSyncScheduler(ctx, time.Duration(secs)*time.Second)
	}
	if raw := os.Getenv("LAB_POLICY_GPU_REFRESH_INTERVAL"); raw != "" {
		secs, err := strconv.Atoi(raw)
		if err != nil || secs < 0 {
			return errors.New("LAB_POLICY_GPU_REFRESH_INTERVAL must be a non-negative integer")
		}
		srv.StartGPURefresh(ctx, time.Duration(secs)*time.Second)
	}
	public := &http.Server{
		Addr:              publicAddr,
		Handler:           srv.PublicHandler(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      30 * time.Second,
		IdleTimeout:       60 * time.Second,
	}
	internal := &http.Server{
		Addr:              internalAddr,
		Handler:           srv.InternalHandler(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       10 * time.Second,
		WriteTimeout:      15 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	go func() {
		t := time.NewTicker(60 * time.Second)
		defer t.Stop()
		for {
			select {
			case <-ctx.Done():
				return
			case <-t.C:
				n, err := st.ExpireReservations(context.Background(), time.Now().UTC(), 200)
				if err != nil {
					logger.Error("sweep reservations", "err", err)
				} else if n > 0 {
					logger.Info("expired stale reservations", "count", n)
				}
				if err := srv.ReconcileCreditStops(ctx); err != nil && ctx.Err() == nil {
					logger.Warn("GPU simulation stop history unavailable")
				}
			}
		}
	}()

	errCh := make(chan error, 2)
	go func() {
		logger.Info("public listener", "addr", publicAddr)
		errCh <- public.ListenAndServe()
	}()
	go func() {
		logger.Info("internal listener", "addr", internalAddr)
		errCh <- internal.ListenAndServe()
	}()
	select {
	case err := <-errCh:
		return err
	case <-ctx.Done():
		shutdownCtx, c := context.WithTimeout(context.Background(), 10*time.Second)
		defer c()
		_ = internal.Shutdown(shutdownCtx)
		return public.Shutdown(shutdownCtx)
	}
}

func parseAccessURL(raw string) *url.URL {
	if raw == "" {
		return nil
	}
	u, err := url.Parse(raw)
	if err != nil || u.Host == "" {
		return nil
	}
	return u
}

func envInt(k string, d int) int {
	if v := os.Getenv(k); v != "" {
		if n, err := strconv.Atoi(v); err == nil {
			return n
		}
	}
	return d
}

func envOr(k, d string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return d
}

// parseTokens reads "runtime:<token>,storage:<token>,provisioner:<token>".
func parseTokens(raw, runtimeToken, storageToken, provisionerToken string) (map[string]string, error) {
	out := map[string]string{}
	roleToken := map[string]string{}
	add := func(role, token string) error {
		if token == "" {
			return nil
		}
		if len(token) < 24 {
			return errors.New("role token must be at least 24 characters")
		}
		if existing, ok := roleToken[role]; ok && existing != token {
			return errors.New("duplicate token for role " + role)
		}
		if existing, ok := out[token]; ok && existing != role {
			return errors.New("the same token must not be shared by different roles")
		}
		roleToken[role] = token
		out[token] = role
		return nil
	}
	// Separate envs let each role come from its own secretKeyRef.
	if err := add("runtime", runtimeToken); err != nil {
		return nil, err
	}
	if err := add("storage", storageToken); err != nil {
		return nil, err
	}
	if err := add("provisioner", provisionerToken); err != nil {
		return nil, err
	}
	for _, part := range strings.Split(raw, ",") {
		part = strings.TrimSpace(part)
		if part == "" {
			continue
		}
		role, token, ok := strings.Cut(part, ":")
		if !ok {
			return nil, errors.New("LAB_POLICY_SERVICE_TOKENS entries must be role:<token>")
		}
		switch role {
		case "runtime", "storage", "provisioner", "pilot-expiry", "personal-image-w1", "student-sync":
		default:
			return nil, errors.New("unknown service role " + role)
		}
		if err := add(role, token); err != nil {
			return nil, err
		}
	}
	if len(out) == 0 {
		return nil, errors.New("LAB_POLICY_SERVICE_TOKENS or per-role tokens are required")
	}
	return out, nil
}

func parsePublicVolumeClaims(raw string) (map[uuid.UUID][]string, error) {
	out := map[uuid.UUID][]string{}
	if strings.TrimSpace(raw) == "" {
		return out, nil
	}
	var in map[string][]string
	if err := json.Unmarshal([]byte(raw), &in); err != nil {
		return nil, fmt.Errorf("LAB_PUBLIC_VOLUME_CLAIMS must be a JSON owner->array map: %w", err)
	}
	for owner, claims := range in {
		id, err := uuid.Parse(owner)
		if err != nil {
			return nil, fmt.Errorf("LAB_PUBLIC_VOLUME_CLAIMS has an invalid owner UUID")
		}
		seen := map[string]bool{}
		for _, c := range claims {
			if c != "models" && c != "datasets" {
				return nil, fmt.Errorf("LAB_PUBLIC_VOLUME_CLAIMS only permits models/datasets")
			}
			if seen[c] {
				continue
			}
			seen[c] = true
			out[id] = append(out[id], c)
		}
		if len(out[id]) == 0 {
			delete(out, id)
		}
	}
	return out, nil
}

func parseApprovedOfflineImages(raw string) ([]string, error) {
	out := []string{}
	seen := map[string]bool{}
	for _, ref := range strings.Split(raw, ",") {
		ref = strings.TrimSpace(ref)
		if ref == "" {
			continue
		}
		at := strings.LastIndex(ref, "@sha256:")
		if at <= 0 || len(ref[at+len("@sha256:"):]) != 64 {
			return nil, fmt.Errorf("LAB_POLICY_APPROVED_OFFLINE_IMAGES must contain exact repo@sha256:<64 hex> references")
		}
		for _, c := range ref[at+len("@sha256:"):] {
			if !((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f')) {
				return nil, fmt.Errorf("LAB_POLICY_APPROVED_OFFLINE_IMAGES digest must be lowercase hex")
			}
		}
		repo := ref[:at]
		if strings.Contains(ref, ":latest") || seen[ref] || strings.Contains(repo[strings.LastIndex(repo, "/")+1:], ":") {
			return nil, fmt.Errorf("duplicate or floating approved image")
		}
		seen[ref] = true
		out = append(out, ref)
	}
	return out, nil
}

func validatePilotScope(hasPilot bool, owners []uuid.UUID) error {
	if !hasPilot {
		return nil
	}
	if len(owners) != 1 {
		return errors.New("pilot-expiry requires exactly one LAB_POLICY_PILOT_OWNERS owner")
	}
	return nil
}

func ownerSet(key string) (map[uuid.UUID]bool, error) {
	ids, err := parsePilotOwners(os.Getenv(key))
	if err != nil {
		return nil, fmt.Errorf("%s requires a distinct list of owner UUIDs", key)
	}
	owners := make(map[uuid.UUID]bool, len(ids))
	for _, id := range ids {
		owners[id] = true
	}
	return owners, nil
}

func parsePilotOwners(raw string) ([]uuid.UUID, error) {
	out := []uuid.UUID{}
	seen := map[uuid.UUID]bool{}
	for _, v := range strings.Split(raw, ",") {
		v = strings.TrimSpace(v)
		if v == "" {
			continue
		}
		id, err := uuid.Parse(v)
		if err != nil || id == uuid.Nil {
			return nil, fmt.Errorf("LAB_POLICY_PILOT_OWNERS must contain non-nil UUIDs")
		}
		if seen[id] {
			return nil, fmt.Errorf("duplicate pilot owner")
		}
		seen[id] = true
		out = append(out, id)
	}
	return out, nil
}

func splitNonempty(raw string) []string {
	out := []string{}
	for _, part := range strings.Split(raw, ",") {
		if v := strings.TrimSpace(part); v != "" {
			out = append(out, v)
		}
	}
	return out
}
func envInt64(name string, def int64) int64 {
	if raw := strings.TrimSpace(os.Getenv(name)); raw != "" {
		if v, err := strconv.ParseInt(raw, 10, 64); err == nil && v > 0 {
			return v
		}
	}
	return def
}

// An omitted owner preserves the existing rollout setting. Reject a malformed
// or accidentally blank configured value instead of expanding the pilot.
func personalImagePilot(value string, present bool) (uuid.UUID, error) {
	if !present {
		return uuid.Nil, nil
	}
	id, err := uuid.Parse(value)
	if err != nil || id == uuid.Nil || id.String() != value {
		return uuid.Nil, errors.New("LAB_POLICY_PERSONAL_IMAGE_PILOT_OWNER requires one canonical non-nil UUID")
	}
	return id, nil
}

// A candidate version may only be pinned for the restricted private CPU pilot.
func pilotVersion(owner uuid.UUID, lookup func(string) (string, bool)) (uuid.UUID, error) {
	val, present := lookup("LAB_POLICY_PERSONAL_IMAGE_PILOT_VERSION")
	if !present {
		return uuid.Nil, nil
	}
	id, err := uuid.Parse(val)
	if owner == uuid.Nil || err != nil || id == uuid.Nil || id.String() != val {
		return uuid.Nil, errors.New("a private template version requires the pilot owner and one canonical non-nil version UUID")
	}
	return id, nil
}
