/**
 * Deployment capability switches.
 *
 * Scratch is disabled for the pilot even when the policy service records an
 * allowance: the per-node data-SSD supply chain is not connected. The portal
 * must not present that allowance as usable storage. Set
 * `VITE_SCRATCH_SUPPLY=enabled` only after W1/W3 validate the real supply.
 */
export const scratchSupplyEnabled = import.meta.env.VITE_SCRATCH_SUPPLY === 'enabled'

export const PREVIEW_NOTE = 'Preview mode — synthetic data.'
