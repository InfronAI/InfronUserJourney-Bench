#!/bin/bash
set -eu
# A07 is a prerequisite check. Do not supply an account or request any hosted model.
test "$(id -u)" != 0 && test -f /.dockerenv || exit 2
test "$HOME" = /home/bench
test "$(ls /sys/class/net)" = lo
grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
grep -Eq '^CapEff:[[:space:]]+0+$' /proc/self/status
cd "$HOME"
mkdir -p workspace profile/User plugins
printf '%s\n' 'sandbox-example' >workspace/journey.txt
chmod 444 workspace/journey.txt
printf '%s\n' '{"telemetry.telemetryLevel":"off","update.mode":"none","extensions.autoUpdate":false,"extensions.autoCheckUpdates":false,"git.enabled":false}' >profile/User/settings.json
export SHELL=/bin/bash VSCODE_CLI=1
ulimit -c 0
timeout --kill-after=12 235 dbus-run-session -- xvfb-run -a --server-args="-screen 0 1400x900x24 -nolisten tcp" bash -c '
  set -eu
  /opt/editor/cursor --disable-gpu --no-sandbox --disable-updates --disable-telemetry --new-window \
    --user-data-dir="$HOME/profile" --extensions-dir="$HOME/plugins" "$HOME/workspace" >cursor.log 2>&1 &
  pid=$!
  for t in $(seq 1 42);do
    if ! kill -0 "$pid" 2>/dev/null;then echo "stopped";tail -4 cursor.log;exit 4;fi
    sleep 4
    scrot -z -o "/tmp/cursor.png"
    n=$(stat -c "%s" /tmp/cursor.png)
    if [ "$n" -ge 29500 ];then
      sleep 6
      scrot -z -o "/tmp/cursor.png"
      printf "FRAME ";base64 -w0 /tmp/cursor.png;echo
      echo "Rendered" "$t"
      kill -TERM "$pid" || true
      wait "$pid" || true
      exit 0
    fi
  done
  echo "No usable entry screen";tail -5 cursor.log;exit 3
'
sha256sum workspace/journey.txt |cut -d" " -f1
