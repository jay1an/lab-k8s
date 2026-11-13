// Command lab-policy serves the lab platform policy API.
package main

import (
	"context"
	"errors"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"lab.internal/lab-policy/internal/auth"
	"lab.internal/lab-policy/internal/httpapi"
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
	secret := os.Getenv("LAB_POLICY_BRIDGE_SECRET")
	if len(secret) < 32 {
		return errors.New("LAB_POLICY_BRIDGE_SECRET must be at least 32 bytes")
	}
	addr := os.Getenv("LAB_POLICY_LISTEN")
	if addr == "" {
		addr = "127.0.0.1:8099"
	}

	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGINT, syscall.SIGTERM)
	defer cancel()

	st, err := store.Open(ctx, dsn)
	if err != nil {
		return err
	}
	defer st.Close()

	srv := &http.Server{
		Addr: addr,
		Handler: (&httpapi.Server{
			Store: st, Verifier: auth.NewVerifier([]byte(secret), 5*time.Minute), Logger: logger,
		}).Handler(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      30 * time.Second,
		IdleTimeout:       60 * time.Second,
	}

	// Reservation sweeper: the compensation path for a bridge crash between
	// reserve and commit. It never touches committed usage.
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
			}
		}
	}()

	errCh := make(chan error, 1)
	go func() {
		logger.Info("listening", "addr", addr)
		errCh <- srv.ListenAndServe()
	}()
	select {
	case err := <-errCh:
		return err
	case <-ctx.Done():
		shutdownCtx, c := context.WithTimeout(context.Background(), 10*time.Second)
		defer c()
		return srv.Shutdown(shutdownCtx)
	}
}
