# R34G abort task fencing (W2)

Product `99f083c`; additive to `HANDOFF-R34F.md`.

- `abort` while SWITCHED and Home not READY:
  - finds the switch-created `homes.provision_task_id` only for this owner;
  - updates that PENDING/LEASED `provision` task to `FAILED`, error_code
    `MIGRATION_ABORTED`, clears `lease_until`; history/audit retained;
  - restores the old NFS Home fields and clears `provision_task_id`;
  - late init/READY/FAILED reports on that task conflict (terminal FAILED), cannot revive it;
  - a later `begin` succeeds because no open task remains.
- `abort` on COPYING has no task to cancel.
- It never touches another owner's tasks or unrelated history.
- **W3 prerequisite:** before calling abort for a SWITCHED migration, verify/restore the actual
  old canonical PVC/binding. A `wrong-PVC` check must stop without calling W2 abort; writes
  remain blocked (state stays SWITCHED). W2 abort only restores the Policy Home row/checkpoint;
  it is not proof that physical files/PVC were rolled back.
- No CLI syntax change; existing `abort --owner ... --actor ... --reason ...` remains.
