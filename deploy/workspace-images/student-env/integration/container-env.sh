# Template startup fragment: set trusted identity env in the workspace container.
# CODER_WORKSPACE_ID comes from Coder; IMAGE_DIGEST must be the digest-pinned image actually
# running (not a user form value). LAB_PYPI_URL is optional and has no credentials.
export LAB_ENV_WORKSPACE_ID="${CODER_WORKSPACE_ID:?workspace UUID required}"
export LAB_ENV_IMAGE_DIGEST="${WORKSPACE_IMAGE_DIGEST:?pinned image digest required}"
# export LAB_PYPI_URL="https://packages.example.invalid/simple/"
python3 /opt/lab-student-env/student_env.py ensure
