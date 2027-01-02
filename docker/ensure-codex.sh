#!/bin/sh
# Installs OpenAI's Codex CLI in the user's home, in the /data volume, and keeps it current (item
# codex-in-docker). Only when AGENTLOOP_CODEX is 1: a deployment on Claude alone downloads nothing.
# Run by the entrypoint as the user, never as root.
#
# It is OpenAI's own installer, which needs no node: it checks what it downloads, keeps it in
# ~/.codex/packages and links ~/.local/bin/codex. Nothing updates codex between starts, so the
# installer is run at every one; it downloads no release that is there already. As in
# agentloop-ensure-claude, it is downloaded to a file rather than piped to a shell.
#
# A codex that is missing is tried for again after each wait, and when every try has failed this
# says so and ends with 1. One that is there and runs is updated in a single try, and kept as it
# is when that fails: a start must not wait on the network for a codex it has.
#
#   AGENTLOOP_CODEX       1 to have codex; anything else does nothing here
#   CODEX_RELEASE         the version to install, such as 0.178.0; the latest when unset
#   CODEX_INSTALL_WAITS   the seconds to wait before each retry; "5 20" when unset

set -u

[ "${AGENTLOOP_CODEX:-}" = "1" ] || exit 0

say() { printf 'agentloop-entrypoint: %s\n' "$*"; }
warn() { printf 'agentloop-entrypoint: %s\n' "$*" >&2; }

installer_url=https://chatgpt.com/codex/install.sh
codex="$HOME/.local/bin/codex"

had=""
if [ -x "$codex" ] && had="$("$codex" --version 2>/dev/null)"; then
    waits=""
    say "$had is in $HOME/.local: looking for ${CODEX_RELEASE:-the latest}"
else
    had=""
    waits="${CODEX_INSTALL_WAITS-5 20}"
    say "codex is not in $HOME/.local: downloading ${CODEX_RELEASE:-the latest}"
fi

mkdir -p "$HOME" || exit 1
work="$(mktemp -d "$HOME/.codex-install.XXXXXX")" || { warn "could not make a folder to install codex from"; exit 1; }
trap 'rm -rf "$work"' EXIT

# CODEX_HOME is an account's folder, where the program itself does not belong. CODEX_INSTALL_DIR
# would put it off PATH.
try() {
    curl -fsSL --retry 2 --connect-timeout 10 --max-time 60 -o "$work/install.sh" "$installer_url" \
        || { warn "codex's installer could not be downloaded (curl ended with $?)"; return 1; }
    env -u CODEX_HOME -u CODEX_INSTALL_DIR CODEX_NON_INTERACTIVE=1 CODEX_RELEASE="${CODEX_RELEASE:-latest}" \
        sh "$work/install.sh" </dev/null \
        || { warn "codex's installer failed (it ended with $?)"; return 1; }
    [ -x "$codex" ] \
        || { warn "codex's installer ended, but left no codex in $HOME/.local/bin"; return 1; }
}

if try; then
    installed=1
else
    installed=0
    for wait in $waits; do
        say "trying again in $wait s"
        sleep "$wait"
        if try; then
            installed=1
            break
        fi
    done
fi

if version="$("$codex" --version 2>/dev/null)"; then
    if [ "$installed" = 1 ]; then
        say "$version installed in $HOME/.local"
    else
        warn "codex could not be updated: $version is kept, and the next start tries again"
    fi
    exit 0
fi
warn "codex could not be installed: a Codex account's sessions fail with \"codex not found\" until it is, and the next start tries again"
exit 1
