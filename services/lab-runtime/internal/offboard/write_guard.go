package offboard

import (
	"context"
	"errors"
	"fmt"

	"lab.example.org/lab-runtime/internal/policy"
	"lab.example.org/lab-runtime/internal/project"
)

// Admission must already reject the revoked generation. Until then even the
// inventory and the optional Coder account suspension must wait.
func (e *Executor) admissionReady(ctx context.Context, user policy.User) (bool, error) {
	ex := user.Exchange
	ns, found, err := e.Kube.GetObject(ctx, project.NamespaceResource, "", user.Namespace)
	if err != nil {
		return false, fmt.Errorf("read exchange namespace: %w", err)
	}
	if !found {
		return false, errors.New("exchange offboard namespace is missing")
	}
	if !namespaceRevocationEffective(ns, ex) {
		return false, nil
	}
	if err := bindingEvidencePresent(ex); err != nil {
		return false, err
	}
	if err := namespaceVolumeEvidence(ns, ex); err != nil {
		return false, err
	}
	if err := e.verifyRealVolume(ctx, user, ex); err != nil {
		return false, err
	}
	return true, nil
}

func (e *Executor) writeAllowed(ctx context.Context, state *State) error {
	if e.Identity != "" && (state.LeaseHolder != e.Identity || !state.LeaseUntil.After(e.now())) {
		return errors.New("exchange offboard state lease was lost")
	}
	return ctx.Err()
}

// Bound even the last Coder GET and POST by the remaining lease.
func (e *Executor) writeContext(ctx context.Context, state *State) (context.Context, context.CancelFunc) {
	if e.Identity == "" {
		return context.WithCancel(ctx)
	}
	return context.WithTimeout(ctx, state.LeaseUntil.Sub(e.now()))
}

// Every individual Coder write needs a fresh binding, namespace and volume.
// Slow remote reads can outlive our lease or the controller's leadership.
func (e *Executor) confirmWrite(ctx context.Context, state *State, expected *policy.ExchangeProjection, requireSuspend bool) error {
	if err := e.writeAllowed(ctx, state); err != nil {
		return err
	}
	ds, err := e.Policy.DesiredState(ctx, 0)
	if err != nil {
		return fmt.Errorf("re-read Policy before write: %w", err)
	}
	user, found, err := findOwner(ds, e.OwnerID)
	if err != nil {
		return err
	}
	if !found || user.Exchange == nil {
		return errors.New("revocation binding disappeared before write")
	}
	current := user.Exchange
	if current.StorageID != expected.StorageID || current.Claim != expected.Claim ||
		current.Generation != expected.Generation || current.PVCUID != expected.PVCUID ||
		current.VolumeHandle != expected.VolumeHandle || current.Phase != "revoked" {
		return errors.New("revocation generation or binding changed before write")
	}
	if requireSuspend && !current.FullAccountDisabled {
		return errors.New("full-account-disabled fact was withdrawn before account suspension")
	}
	if user.Namespace != userNamespaceFor(e.OwnerID) {
		return errors.New("owner namespace changed before write")
	}
	ns, found, err := e.Kube.GetObject(ctx, project.NamespaceResource, "", user.Namespace)
	if err != nil {
		return fmt.Errorf("re-read namespace before write: %w", err)
	}
	if !found || !namespaceRevocationEffective(ns, current) {
		return errors.New("revoked generation is not effective in admission annotations before write")
	}
	if err := namespaceVolumeEvidence(ns, current); err != nil {
		return fmt.Errorf("namespace volume evidence before write: %w", err)
	}
	if err := e.verifyRealVolume(ctx, user, current); err != nil {
		return fmt.Errorf("recheck volume evidence before write: %w", err)
	}
	return e.writeAllowed(ctx, state)
}
