// The built-in linear examples must match the files used by CPU preparation.
export { default as linear } from '../../../../services/lab-runtime/internal/training/examples/train.py?raw'
export { default as ddp } from '../../../../services/lab-runtime/internal/training/examples/train_ddp.py?raw'
// Run as a user project. The portal never injects it into a linear example.
export { default as fsdp } from './train_fsdp.py?raw'
