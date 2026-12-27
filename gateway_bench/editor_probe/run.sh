#!/bin/bash
set -eu
test "$(id -u)" != 0
test "$(ls /sys/class/net)" = lo
test "$HOME" = /home/bench
# The unprivileged editor test runner relies on the offline container for isolation.
test -f /.dockerenv
grep -Eq '^NoNewPrivs:[[:space:]]+1$' /proc/self/status
grep -Eq '^CapEff:[[:space:]]+0+$' /proc/self/status
cd "$HOME"
mkdir -p lab-{a,b}/.vscode profile/User plugins
ulimit -c 0
export VSCODE_CLI=1 SHELL=/bin/bash
test -x /usr/bin/xdotool
export JB_VIRTUAL_UI=1400x900
printf '%s\n' '{"journeybench.allowExternalFixture":true}' >lab-a/.vscode/settings.json
printf '%s\n' '{"journeybench.allowExternalFixture":false}' >lab-b/.vscode/settings.json
printf '%s\n' '{"telemetry.telemetryLevel":"off","update.mode":"none","extensions.autoUpdate":false,"extensions.autoCheckUpdates":false,"workbench.startupEditor":"none","git.enabled":false,"security.workspace.trust.startupPrompt":"never","window.restoreWindows":"none","workbench.enableExperiments":false}' >profile/User/settings.json
sha256sum lab-{a,b}/.vscode/settings.json >before.sha256
for folder in lab-a lab-b lab-a; do
  rm -f /tmp/journey-result.json
  status=0
  timeout --kill-after=12 300 dbus-run-session -- xvfb-run -a --server-args="-screen 0 1400x900x24 -nolisten tcp" \
    /opt/code/code --no-sandbox --disable-gpu --disable-telemetry --disable-updates --new-window --skip-welcome --skip-release-notes \
    --disable-workspace-trust --user-data-dir="$HOME/profile" --extensions-dir="$HOME/plugins" \
    --extensionDevelopmentPath=/opt/probe --extensionTestsPath=/opt/probe/tests.js "$HOME/$folder" >runner.log 2>&1 || status=$?
  if test -s /tmp/journey-result.json; then
    printf 'PROBE ';cat /tmp/journey-result.json;echo
  else
    echo "INCOMPLETE $folder $status"
    tail -12 runner.log
    exit 1
  fi
  for frame in /tmp/model-{options,provider}.png;do
    if test -s "$frame";then
      printf 'FRAME ';base64 -w0 "$frame";echo;rm -f "$frame"
    fi
  done
  if test "$status" != 0; then tail -10 runner.log;exit "$status";fi
done
sha256sum --check --quiet before.sha256
echo CHECKED
