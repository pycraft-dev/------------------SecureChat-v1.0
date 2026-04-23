#!/usr/bin/env bash
# WSL runner for APK build. Called from build_apk.bat.
# Args:
#   $1 - project dir (WSL path)
#   $2 - debug log path (WSL path, optional)

PROJECT_DIR="$1"
LOG_PATH="$2"

log_line() {
  if [ -n "$LOG_PATH" ]; then
    printf '%s\n' "$1" >> "$LOG_PATH" 2>/dev/null || true
  fi
}

if [ -z "$PROJECT_DIR" ]; then
  echo "[WSL] ERROR: PROJECT_DIR arg is empty"
  exit 2
fi

cd "$PROJECT_DIR" || { echo "[WSL] ERROR: cannot cd to $PROJECT_DIR"; exit 2; }

# #region agent log
PY_BIN=$(command -v python3 2>/dev/null)
PY_VER=$(python3 --version 2>&1)
VENV_MOD_OK=$(python3 -m venv --help >/dev/null 2>&1 && echo ok || echo missing)
ENSUREPIP_OK=$(python3 -c 'import ensurepip' 2>/dev/null && echo ok || echo missing)
APT_VENV_PKG=$(dpkg -l 'python3.12-venv' 2>/dev/null | awk '/^ii/ {print $2}' | head -n1)
if [ -z "$APT_VENV_PKG" ]; then
  APT_VENV_PKG=$(dpkg -l 'python3-venv' 2>/dev/null | awk '/^ii/ {print $2}' | head -n1)
fi
if [ -z "$APT_VENV_PKG" ]; then APT_VENV_PKG=none; fi
PIP_OK=$(python3 -m pip --version >/dev/null 2>&1 && echo ok || echo missing)
VENV_DIR_STATE=none
VENV_ACTIVATE=no
if [ -d .venv_wsl ]; then
  VENV_DIR_STATE=exists
  if [ -f .venv_wsl/bin/activate ]; then
    VENV_ACTIVATE=yes
  fi
fi
TS=$(date +%s%3N)

log_line "{\"sessionId\":\"75c945\",\"hypothesisId\":\"H1,H2,H3,H5,H6\",\"location\":\"build_apk_wsl.sh:entry\",\"message\":\"wsl_env_diag\",\"data\":{\"python_bin\":\"${PY_BIN}\",\"python_ver\":\"${PY_VER}\",\"venv_module\":\"${VENV_MOD_OK}\",\"ensurepip\":\"${ENSUREPIP_OK}\",\"apt_venv_pkg\":\"${APT_VENV_PKG}\",\"pip\":\"${PIP_OK}\",\"venv_dir\":\"${VENV_DIR_STATE}\",\"venv_activate\":\"${VENV_ACTIVATE}\",\"cwd\":\"${PROJECT_DIR}\"},\"timestamp\":${TS}}"

echo "[WSL-diag] python=${PY_VER} venv_module=${VENV_MOD_OK} ensurepip=${ENSUREPIP_OK} apt_pkg=${APT_VENV_PKG} pip=${PIP_OK} venv_dir=${VENV_DIR_STATE} venv_activate=${VENV_ACTIVATE}"
# #endregion

set -e

# Auto-install python3-venv / python3.12-venv if ensurepip is missing.
# Tries non-interactive sudo (works if NOPASSWD is configured for apt).
if [ "$ENSUREPIP_OK" = "missing" ]; then
  # #region agent log - diagnose apt/network state before install attempt
  set +e
  NET_PING=$(ping -c1 -W2 8.8.8.8 >/dev/null 2>&1 && echo ok || echo fail)
  DNS_UBUNTU=$(ping -c1 -W2 security.ubuntu.com >/dev/null 2>&1 && echo ok || echo fail)
  DNS_ARCHIVE=$(ping -c1 -W2 archive.ubuntu.com >/dev/null 2>&1 && echo ok || echo fail)
  APT_POLICY=$(apt-cache policy python3.12-venv 2>&1 | head -n 12)
  APT_SRC=$(cat /etc/apt/sources.list 2>/dev/null | grep -vE '^\s*(#|$)' | head -n 6)
  RESOLV=$(cat /etc/resolv.conf 2>/dev/null | grep -E '^(nameserver|search)' | head -n 5)
  set -e
  TS_NET=$(date +%s%3N)
  APT_POLICY_SAFE=$(printf '%s' "$APT_POLICY" | tr '\n\r\t"\\' '     ' | head -c 400)
  APT_SRC_SAFE=$(printf '%s' "$APT_SRC" | tr '\n\r\t"\\' '     ' | head -c 400)
  RESOLV_SAFE=$(printf '%s' "$RESOLV" | tr '\n\r\t"\\' '     ' | head -c 200)
  log_line "{\"sessionId\":\"75c945\",\"runId\":\"post-fix\",\"hypothesisId\":\"H8,H9,H10,H11\",\"location\":\"build_apk_wsl.sh:net_apt_diag\",\"message\":\"apt_network_diag\",\"data\":{\"ping_ip\":\"${NET_PING}\",\"ping_security_ubuntu\":\"${DNS_UBUNTU}\",\"ping_archive_ubuntu\":\"${DNS_ARCHIVE}\",\"apt_policy_head\":\"${APT_POLICY_SAFE}\",\"apt_sources_head\":\"${APT_SRC_SAFE}\",\"resolv\":\"${RESOLV_SAFE}\"},\"timestamp\":${TS_NET}}"
  echo "[WSL-netdiag] ping_ip=${NET_PING} security.ubuntu.com=${DNS_UBUNTU} archive.ubuntu.com=${DNS_ARCHIVE}"
  # #endregion
  echo "[WSL] ensurepip missing, attempting: sudo -n apt-get install -y python3.12-venv python3-pip"
  set +e
  APT_OUT=$(sudo -n apt-get install -y python3.12-venv python3-pip 2>&1)
  APT_EXIT=$?
  set -e
  ENSUREPIP_AFTER=$(python3 -c 'import ensurepip' 2>/dev/null && echo ok || echo missing)
  # #region agent log
  TS_APT=$(date +%s%3N)
  APT_OUT_SAFE=$(printf '%s' "$APT_OUT" | tr '\n\r\t"' '    ' | head -c 700)
  log_line "{\"sessionId\":\"75c945\",\"runId\":\"post-fix\",\"hypothesisId\":\"H1\",\"location\":\"build_apk_wsl.sh:apt_install\",\"message\":\"apt_auto_install\",\"data\":{\"exit\":${APT_EXIT},\"ensurepip_after\":\"${ENSUREPIP_AFTER}\",\"output\":\"${APT_OUT_SAFE}\"},\"timestamp\":${TS_APT}}"
  # #endregion
  echo "[WSL-apt] exit=${APT_EXIT} ensurepip_after=${ENSUREPIP_AFTER}"
  if [ "$ENSUREPIP_AFTER" != "ok" ]; then
    echo ""
    echo "[WSL] =============================================================="
    echo "[WSL]  Cannot auto-install python3-venv. Run this once in WSL:"
    echo "[WSL]"
    echo "[WSL]    sudo apt update && sudo apt install -y python3.12-venv python3-pip git zip unzip openjdk-17-jdk libffi-dev libssl-dev"
    echo "[WSL]"
    echo "[WSL]  Then retry the APK build."
    echo "[WSL] =============================================================="
    exit 12
  fi
  ENSUREPIP_OK="$ENSUREPIP_AFTER"
fi

# Remove broken .venv_wsl from previous failed attempts (dir exists but activate script missing).
if [ -d .venv_wsl ] && [ ! -f .venv_wsl/bin/activate ]; then
  echo "[WSL] Removing broken .venv_wsl (activate script missing)"
  # #region agent log
  TS2=$(date +%s%3N)
  log_line "{\"sessionId\":\"75c945\",\"runId\":\"post-fix\",\"hypothesisId\":\"H2\",\"location\":\"build_apk_wsl.sh:cleanup\",\"message\":\"removing_broken_venv\",\"data\":{\"venv_dir\":\"${VENV_DIR_STATE}\",\"venv_activate\":\"${VENV_ACTIVATE}\"},\"timestamp\":${TS2}}"
  # #endregion
  rm -rf .venv_wsl
fi

if [ ! -d .venv_wsl ]; then
  echo "[WSL] Creating .venv_wsl via python3 -m venv..."
  set +e
  VENV_OUT=$(python3 -m venv .venv_wsl 2>&1)
  VENV_EXIT=$?
  set -e
  POST_ACTIVATE=$(test -f .venv_wsl/bin/activate && echo yes || echo no)
  # #region agent log
  TS3=$(date +%s%3N)
  VENV_OUT_SAFE=$(printf '%s' "$VENV_OUT" | tr '\n\r\t"' '    ' | head -c 700)
  log_line "{\"sessionId\":\"75c945\",\"runId\":\"post-fix\",\"hypothesisId\":\"H1,H2,H6\",\"location\":\"build_apk_wsl.sh:after_venv_create\",\"message\":\"venv_create_result\",\"data\":{\"exit\":${VENV_EXIT},\"activate_after_create\":\"${POST_ACTIVATE}\",\"output\":\"${VENV_OUT_SAFE}\"},\"timestamp\":${TS3}}"
  # #endregion
  echo "[WSL-venv-create] exit=${VENV_EXIT} activate=${POST_ACTIVATE}"
  if [ -n "$VENV_OUT" ]; then
    echo "$VENV_OUT"
  fi
  if [ "$VENV_EXIT" -ne 0 ] || [ "$POST_ACTIVATE" != "yes" ]; then
    echo "[WSL] ERROR: venv creation failed."
    echo "[WSL] Install python3-venv in WSL: sudo apt update && sudo apt install -y python3-venv python3.12-venv"
    exit 11
  fi
fi
# shellcheck disable=SC1091
source .venv_wsl/bin/activate
python -m pip install -U pip setuptools wheel
pip install -r requirements.txt
if ! command -v buildozer >/dev/null 2>&1; then
  pip install buildozer cython==0.29.36
fi
# Improve git transport stability for large submodule downloads in WSL.
export GIT_HTTP_VERSION=HTTP/1.1
export GIT_TERMINAL_PROMPT=0

# sdkmanager may prompt for license acceptance during first run.
# Pipe "yes" so the non-interactive Windows launcher does not hang.
# Retry once to survive transient git network EOF errors.
for attempt in 1 2; do
  if yes | buildozer android debug; then
    exit 0
  fi

  if [ "$attempt" -lt 2 ]; then
    echo "[WSL] buildozer failed (attempt ${attempt}), retrying once..."
    # Clean partial libjxl/highway checkout from failed SDL2_image submodule clone.
    rm -rf /tmp/securechat_build/android/platform/build-*/build/bootstrap_builds/sdl2/jni/SDL2_image/external/libjxl || true
    rm -rf /tmp/securechat_build/android/platform/build-*/build/bootstrap_builds/sdl2/jni/SDL2_image/.git/modules/external/libjxl || true
  fi
done

exit 1
