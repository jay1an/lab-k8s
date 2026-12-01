# R31K Home identity conflict (W2)

Product `597c04e`.

Decision now reads the immutable `home_identities(owner_id) -> uid,gid` row and compares it
with the Home row before allow:

- both exist and differ -> deny `HOME_NOT_READY` ("identity conflicts with registered POSIX");
- Longhorn Home with no identity row -> deny `HOME_NOT_READY`;
- legacy NFS with no identity row -> allowed with its trusted Home UID/GID (compatibility);
- missing Home UID/GID/volume/class behavior unchanged from R31J;
- Home values are never used to overwrite the registration, and no fixture values are
  hard-coded in production.

Allowed Decision still carries `home_claim/home_volume/home_uid/home_gid/home_class`.
No migration/config/API change.
