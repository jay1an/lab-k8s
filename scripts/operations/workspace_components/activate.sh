# The same fresh Python environment as deploy/workspace-templates/pod.tf.j2.
# stdin contains the tracked bootstrap program. No persistent home is mounted.
set -eu
umask 077
mkdir -p "$HOME"
cat > /tmp/student_env.py
python3 -IB /tmp/student_env.py ensure > /tmp/ensure
activation=$(python3 -IB /tmp/student_env.py shell)
eval "$activation"
if [ "$1" != cpu ]; then
  stack=/opt/py313/lib/python3.13/site-packages
  test -f "$stack/torch/__init__.py"
  printf '%s\n' "$stack" > "$VIRTUAL_ENV/lib/python3.13/site-packages/lab-r33-stack.pth"
fi
exec python -B -c "$2"
