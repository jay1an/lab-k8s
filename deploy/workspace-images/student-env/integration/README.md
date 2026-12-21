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
