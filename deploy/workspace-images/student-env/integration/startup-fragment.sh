# Append to the workspace startup script after container identity is available.
# Runs only inside this workspace container; never edit a shared .bashrc.
python3 /opt/lab-student-env/student_env.py ensure
eval "$(python3 /opt/lab-student-env/student_env.py shell)"
python3 /opt/lab-student-env/student_env.py profile --profile "$HOME/.profile" \
  --tool-python /opt/lab-student-env/student_env.py
# code-server is started with a container-local --user-data-dir in the workspace template.
if [ -d /tmp/coder-code-server/data ]; then
  python3 /opt/lab-student-env/student_env.py vscode-settings \
    --vscode-settings /tmp/coder-code-server/data/User/settings.json \
    --tool-python "$HOME/.lab-env/workspaces/$LAB_ENV_WORKSPACE_ID/${LAB_ENV_IMAGE_DIGEST#sha256:}/current/bin/python"
fi
