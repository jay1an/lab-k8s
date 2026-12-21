# Workspace startup integration

The template starts the container with `CODER_WORKSPACE_ID` and the actual pinned image digest
available as `WORKSPACE_IMAGE_DIGEST`. `container-env.sh` maps those to the shared W1 interface
`LAB_ENV_WORKSPACE_ID` / `LAB_ENV_IMAGE_DIGEST` and calls `student_env.py ensure`. It does not
touch the image, install torch, or use the network. `LAB_PYPI_URL` is an optional credential-free
HTTPS `/simple/` URL; W1 does not persist proxy credentials in Home.

`startup-fragment.sh` is appended to the existing workspace startup script. It installs one
dynamic profile marker (the marker selects env by workspace ID/digest at shell time, never a
hardcoded parallel-workspace path), and merges a container-local VS Code setting only if no
interpreter was already chosen. It never overwrites existing profile content or user settings.
The container-local code-server user-data-dir is used so parallel workspaces do not share the
interpreter setting. Existing interpreters/project venvs remain selectable; project venv logic
is not overridden.

`student_env.py shell` emits environment variables for the current `(workspace, digest, ABI)`;
the profile marker evaluates it for new login shells, and the same interpreter is recorded for
VS Code settings and the optional Jupyter `python3` kernel alias. If the base image has no
`ipykernel`, no kernel is created and `jupyter=false` is recorded; no Jupyter support is faked.


## Coder process startup order (R53-02)

`startup-fragment.sh` now evaluates `student_env.py shell` in the startup process, so the
current startup shell and any children inherit the environment. A child's export cannot reach
the Coder agent, SSH server, JupyterLab process, or code-server after they have started; the
template must also inject the per-workspace environment at container level using
`template-env.tf` (`LAB_ENV_WORKSPACE_ID`, actual digest, `VIRTUAL_ENV`, `PATH`,
`JUPYTER_PATH`). Login shells use the dynamic marker in `.profile`; non-login shells inherit
the container environment; code-server uses the container-local user-data-dir setting; the
Jupyter script starts with `JUPYTER_PATH` and the same environment Python. The fragment never
edits a shared `.bashrc` or writes a hardcoded parallel-workspace path. If the image has no
`ipykernel`, no kernel is advertised; if it does, the `python3` alias and kernel argv use the
same interpreter as the terminal. Existing user interpreter/project-venv selections are
preserved. No template is modified by this repository.
