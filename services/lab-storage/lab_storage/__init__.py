"""Narrow, idempotent Home provisioning executor for the lab Coder platform.

The package deliberately contains no UI, no policy decisions and no generic
command runner. It turns one validated task (Coder user UUID + desired quota)
into a durable POSIX/project identity, a root-controlled home directory with a
hard project quota, and a Retain PV/PVC pair bound to that identity.
"""

__all__ = ["model", "config", "registry", "allocator", "kube", "provisioner", "api", "cli"]
