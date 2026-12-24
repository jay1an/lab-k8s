package main

import (
	"context"
	"crypto/tls"
	"crypto/x509"
	"errors"
	"flag"
	"fmt"
	"log"
	"net"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"lab.example/exchange-dav/internal/exchange"
)

func main() {
	var (
		listen         = flag.String("listen", ":8443", "HTTPS listen address")
		dataDir        = flag.String("data-dir", "/data", "mounted exchange volume root")
		authFile       = flag.String("auth-file", "/run/exchange/auth/auth.json", "server-side credential document")
		tlsCert        = flag.String("tls-cert", "/run/exchange/tls/tls.crt", "TLS certificate")
		tlsKey         = flag.String("tls-key", "/run/exchange/tls/tls.key", "TLS private key")
		mountInfoFile  = flag.String("mountinfo-file", "/proc/self/mountinfo", "Linux mount table; test override requires W4_EXCHANGE_TEST_MOUNTINFO=1")
		expectedFSType = flag.String("expected-fstype", "", "required expected data mount filesystem type (Longhorn RWX uses nfs4)")
		expectedSource = flag.String("expected-source", "", "required expected volume handle substring in the data mount source")
		expectedUID    = flag.Int("expected-uid", 0, "required bound POSIX UID for the process and mounted files directory")
		homeSource     = flag.String("home-source", "", "optional private Home Longhorn handle")
	)
	flag.Parse()

	if err := run(*listen, *dataDir, *authFile, *tlsCert, *tlsKey, *mountInfoFile,
		*expectedFSType, *expectedSource, *expectedUID, *homeSource); err != nil {
		log.Printf("exchange-dav startup refused: %v", err)
		os.Exit(1)
	}
}

func run(listen, dataDir, authFile, tlsCert, tlsKey, mountInfoFile, expectedFSType, expectedSource string, expectedUID int, homeSource string) error {
	if os.Geteuid() == 0 {
		return errors.New("refusing to run as root; run as the bound non-root UID")
	}
	if expectedUID <= 0 {
		return errors.New("--expected-uid is required")
	}
	if os.Geteuid() != expectedUID {
		return fmt.Errorf("process UID %d does not match required UID %d", os.Geteuid(), expectedUID)
	}
	if expectedFSType == "" || expectedSource == "" {
		return errors.New("--expected-fstype and --expected-source are required")
	}
	if mountInfoFile != "/proc/self/mountinfo" && os.Getenv("W4_EXCHANGE_TEST_MOUNTINFO") != "1" {
		return errors.New("mountinfo override is only allowed in isolated tests (W4_EXCHANGE_TEST_MOUNTINFO=1)")
	}
	auth, err := exchange.NewAuthManager(authFile)
	if err != nil {
		return err
	}
	cfg, err := auth.StartupConfig()
	if err != nil {
		return err
	}
	log.Printf("exchange-dav generation=%d uid=%d", cfg.Generation, os.Geteuid())

	fs, err := exchange.NewSecureFS(dataDir)
	if err != nil {
		return err
	}
	if err := exchange.VerifyMount(dataDir, mountInfoFile, expectedFSType, expectedSource); err != nil {
		return err
	}
	if err := exchange.VerifyDataDirectory(dataDir, expectedUID); err != nil {
		return err
	}
	if err := exchange.VerifyWritable(dataDir); err != nil {
		return err
	}
	if err := exchange.CleanupStaleTemps(dataDir); err != nil {
		return fmt.Errorf("stale upload cleanup failed: %w", err)
	}
	cert, err := tls.LoadX509KeyPair(tlsCert, tlsKey)
	if err != nil {
		return fmt.Errorf("TLS certificate/key unavailable: %w", err)
	}
	leaf, err := x509.ParseCertificate(cert.Certificate[0])
	if err != nil {
		return fmt.Errorf("TLS certificate parse failed: %w", err)
	}
	now := time.Now()
	if now.Before(leaf.NotBefore) || now.After(leaf.NotAfter) {
		return fmt.Errorf("TLS certificate is not valid at the current time")
	}
	if len(leaf.DNSNames) == 0 && len(leaf.IPAddresses) == 0 {
		return errors.New("TLS certificate has no SAN; hostname verification would be impossible")
	}
	tlsConfig := &tls.Config{
		MinVersion:   tls.VersionTLS12,
		Certificates: []tls.Certificate{cert},
	}
	prefix := "/" + cfg.NCUID + "/" + cfg.StorageID
	server, err := exchange.NewServer(auth, fs, prefix)
	if err != nil {
		return err
	}
	if homeSource != "" {
		if err := exchange.VerifyHomeMount("/personal", mountInfoFile, homeSource, expectedUID); err != nil {
			return err
		}
		server.EnableHome("/personal")
	}
	ln, err := net.Listen("tcp", listen)
	if err != nil {
		return err
	}
	httpServer := &http.Server{
		Handler:           server.Handler(),
		TLSConfig:         tlsConfig,
		ReadHeaderTimeout: 15 * time.Second,
		IdleTimeout:       120 * time.Second,
		MaxHeaderBytes:    64 << 10,
	}
	tlsListener := tls.NewListener(ln, tlsConfig)
	errCh := make(chan error, 1)
	go func() {
		log.Printf("exchange-dav listening on %s", listen)
		errCh <- httpServer.Serve(tlsListener)
	}()
	signals := make(chan os.Signal, 1)
	signal.Notify(signals, syscall.SIGINT, syscall.SIGTERM)
	select {
	case sig := <-signals:
		log.Printf("exchange-dav stopping on signal %s", sig)
		ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		if err := httpServer.Shutdown(ctx); err != nil {
			_ = httpServer.Close()
		}
		return nil
	case err := <-errCh:
		if errors.Is(err, http.ErrServerClosed) {
			return nil
		}
		return err
	}
}
