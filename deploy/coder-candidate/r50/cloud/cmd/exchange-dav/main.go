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

type options struct {
	listen, dataDir, authFile, tlsCert, tlsKey, mountInfoFile string
	expectedFSType, expectedSource, homeSource                string
	expectedUID                                               int
	projectsOnly                                              bool
}

func main() {
	var opts options
	flag.StringVar(&opts.listen, "listen", ":8443", "HTTPS listen address")
	flag.StringVar(&opts.dataDir, "data-dir", "/data", "experiment disk root, empty in projects-only mode")
	flag.StringVar(&opts.authFile, "auth-file", "/run/exchange/auth/auth.json", "server-side credential document")
	flag.StringVar(&opts.tlsCert, "tls-cert", "/run/exchange/tls/tls.crt", "TLS certificate")
	flag.StringVar(&opts.tlsKey, "tls-key", "/run/exchange/tls/tls.key", "TLS private key")
	flag.StringVar(&opts.mountInfoFile, "mountinfo-file", "/proc/self/mountinfo", "Linux mount table")
	flag.StringVar(&opts.expectedFSType, "expected-fstype", "", "required experiment disk filesystem type")
	flag.StringVar(&opts.expectedSource, "expected-source", "", "required experiment disk volume handle")
	flag.IntVar(&opts.expectedUID, "expected-uid", 0, "bound POSIX UID")
	flag.StringVar(&opts.homeSource, "home-source", "", "private Home Longhorn handle")
	flag.BoolVar(&opts.projectsOnly, "projects-only", false, "expose only project and run views on Home")
	flag.Parse()
	if err := opts.run(); err != nil {
		log.Printf("exchange-dav startup refused: %v", err)
		os.Exit(1)
	}
}

func (o options) routes(auth *exchange.AuthManager, prefix string) (*exchange.Server, error) {
	if o.projectsOnly {
		if o.homeSource == "" || o.dataDir != "" || o.expectedFSType != "" || o.expectedSource != "" {
			return nil, errors.New("projects-only mode requires Home and no experiment disk")
		}
	} else if o.dataDir == "" || o.expectedFSType == "" || o.expectedSource == "" {
		return nil, errors.New("experiment disk binding is incomplete")
	}
	const personal = "/personal"
	if o.homeSource != "" {
		if err := exchange.VerifyHomeMount(personal, o.mountInfoFile, o.homeSource, o.expectedUID); err != nil {
			return nil, err
		}
	}
	if o.projectsOnly {
		return exchange.NewProjectServer(auth, personal, prefix)
	}
	if err := exchange.VerifyMount(o.dataDir, o.mountInfoFile, o.expectedFSType, o.expectedSource); err != nil {
		return nil, err
	}
	if err := exchange.VerifyDataDirectory(o.dataDir, o.expectedUID); err != nil {
		return nil, err
	}
	if err := exchange.VerifyWritable(o.dataDir); err != nil {
		return nil, err
	}
	if err := exchange.CleanupStaleTemps(o.dataDir); err != nil {
		return nil, fmt.Errorf("stale upload cleanup failed: %w", err)
	}
	fs, err := exchange.NewSecureFS(o.dataDir)
	if err != nil {
		return nil, err
	}
	server, err := exchange.NewServer(auth, fs, prefix)
	if err == nil && o.homeSource != "" {
		server.EnableHome(personal)
	}
	return server, err
}

func (o options) run() error {
	if os.Geteuid() == 0 {
		return errors.New("refusing to run as root; run as the bound non-root UID")
	}
	if o.expectedUID <= 0 {
		return errors.New("--expected-uid is required")
	}
	if os.Geteuid() != o.expectedUID {
		return fmt.Errorf("process UID %d does not match required UID %d", os.Geteuid(), o.expectedUID)
	}
	if o.mountInfoFile != "/proc/self/mountinfo" && os.Getenv("W4_EXCHANGE_TEST_MOUNTINFO") != "1" {
		return errors.New("mountinfo override is only allowed in isolated tests (W4_EXCHANGE_TEST_MOUNTINFO=1)")
	}
	auth, err := exchange.NewAuthManager(o.authFile)
	if err != nil {
		return err
	}
	cfg, err := auth.StartupConfig()
	if err != nil {
		return err
	}
	log.Printf("exchange-dav generation=%d uid=%d", cfg.Generation, os.Geteuid())

	cert, err := tls.LoadX509KeyPair(o.tlsCert, o.tlsKey)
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
	server, err := o.routes(auth, prefix)
	if err != nil {
		return err
	}
	ln, err := net.Listen("tcp", o.listen)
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
		log.Printf("exchange-dav listening on %s", o.listen)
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
