#!/bin/sh
# Makes sure claude is installed in the user's home, in the /data volume (item docker-claude-runtime).
# The image carries no claude: on the first start - or whenever it is missing - this installs it with
# Anthropic's native installer into ~/.local (~/.local/bin/claude, its versions in
# ~/.local/share/claude). A claude that is there and runs is asked to update itself, in a single
# try, and kept as it is when that fails (item brew-cli-updates): a start is when no session is on
# it, and claude's documentation does not say that the sessions loops run update it. Its own
# switches against updates are kept to, and AGENTLOOP_UPDATE_CLIS=0, which stops the app's updates
# between starts too (cliupdate.py). Run by the entrypoint as the user, never as root.
#
# The installer is downloaded to a file and run from there rather than piped to a shell, so that a
# download cut short is never half run; it checks the binary it fetches against Anthropic's
# manifest itself. Each try that fails is retried after a longer wait, and when every one has failed
# this says so and ends with 1: the entrypoint starts serve anyway, sessions report that claude is
# not found, and the next start tries again.
#
#   AGENTLOOP_UPDATE_CLIS  0 to leave a claude that is there as it is
#   CLAUDE_INSTALL_WAITS   the seconds to wait before each retry; "5 20" when unset

set -u

say() { printf 'agentloop-entrypoint: %s\n' "$*"; }
warn() { printf 'agentloop-entrypoint: %s\n' "$*" >&2; }

installer_url=https://claude.ai/install.sh
claude="$HOME/.local/bin/claude"

if [ -x "$claude" ] && version="$("$claude" --version 2>/dev/null)"; then
    if [ "${AGENTLOOP_UPDATE_CLIS:-1}" = 0 ] || [ -n "${CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC:-}" ]; then
        say "claude $version is in $HOME/.local, and is left as it is"
        exit 0
    fi
    for switch in "${DISABLE_UPDATES:-0}" "${DISABLE_AUTOUPDATER:-0}"; do
        case "$switch" in
            0|[Ff][Aa][Ll][Ss][Ee]) ;;
            *) say "claude $version is in $HOME/.local, and is left as it is"; exit 0 ;;
        esac
    done
    say "claude $version is in $HOME/.local: looking for a newer one"
    # A start must not wait for ever on the network for a claude it has.
    limit=""
    if command -v timeout >/dev/null; then limit="timeout 300"; fi
    # Split into its words on purpose.
    # shellcheck disable=SC2086
    if $limit "$claude" update </dev/null >/dev/null 2>&1; then
        now="$("$claude" --version 2>/dev/null)" || now=""
        [ "$now" = "$version" ] || say "claude was updated to $now"
    else
        warn "claude could not be updated: $version is kept, and the next start tries again"
    fi
    # What the update left must run; one that does not is installed afresh, below.
    if "$claude" --version >/dev/null 2>&1; then exit 0; fi
fi

say "claude is not in $HOME/.local: installing it (about 200 MB, once)"
mkdir -p "$HOME" || exit 1
work="$(mktemp -d "$HOME/.claude-install.XXXXXX")" || { warn "could not make a folder to install claude from"; exit 1; }
trap 'rm -rf "$work"' EXIT

try() {
    curl -fsSL --retry 2 -o "$work/install.sh" "$installer_url" \
        || { warn "claude's installer could not be downloaded (curl ended with $?)"; return 1; }
    bash "$work/install.sh" \
        || { warn "claude's installer failed (it ended with $?)"; return 1; }
    [ -x "$claude" ] \
        || { warn "claude's installer ended, but left no claude in $HOME/.local/bin"; return 1; }
}

waits="${CLAUDE_INSTALL_WAITS-5 20}"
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

if [ "$installed" = 1 ] && version="$("$claude" --version 2>/dev/null)"; then
    say "claude $version installed in $HOME/.local"
    exit 0
fi
warn "claude could not be installed: sessions fail with \"claude not found\" until it is. The next start tries again."
exit 1
