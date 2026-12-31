"""Refuse what the agent loop must never do, whatever permission mode it runs in.

A PreToolUse hook (see loop-settings.json). Reads the tool call as JSON on stdin and exits 2 with a
reason - which blocks the call and tells the agent why - when it would:

  - push or commit with git: the loop commits each session itself, and nothing is pushed;
  - read a .env file (.env.example is allowed): it holds a project's secrets;
  - read the key the agents reach the server with - the file OVERSEER_KEY_FILE names - or reach
    for it through that variable: tracker.py reads it, and nothing else needs it. The same for
    the loop's own, where the session has its worker's instead: AGENTLOOP_LOOP_KEY_FILE names it;
  - where AGENTLOOP_BREW is 1, change what Homebrew has installed other than through the project's
    Brewfile, which is the one record of a project's tools (item brew-tools).

Deny rules alone are prefix matches: `git -C <repo> push` or `cat .env` walk past them. This looks
anywhere in a shell command, and at every path a file tool is given.

Codex runs it too (item codex-engine), by the same contract: its shell calls arrive as `Bash`, its
patches as `apply_patch` with the patch as the command, and an MCP server's tools as
`mcp__<server>__<tool>`. Every text an MCP call is given is looked at as a command is, since a
server may run what it is sent: Blender's runs any Python. Codex gives two arguments:

  --marks <folder>   leave a file there for each call let through: `command-*` for a shell's,
                     `call-*` for any other. Codex lets a call through when its hook does not run,
                     and says nothing, so the loop holds the session's calls against these.
  --no-tools         refuse every call: the session is only to answer.
"""
import json
import os
import re
import sys
import tempfile

GIT = re.compile(r'''\bgit(?:\.exe)?\b(?:\s+(?:-C\s+(?:"[^"]*"|'[^']*'|\S+)|-c\s+\S+|--?[\w-]+(?:=\S+)?))*\s+(push|commit)(?![\w-])''', re.I)
# A .env file by name - not .env.example, not process.env, not $env:, not .envrc.
ENV = re.compile(r'(?<![\w$])\.env(?!\.example\b)(?:\.[\w-]+)?(?![\w-])', re.I)
# `brew bundle install` is allowed: it installs what the Brewfile lists.
BREW = re.compile(r'\bbrew\s+(install|reinstall|upgrade|uninstall|remove|rm|tap|untap|link|unlink)(?![\w-])')
# The files a patch names: `*** Update File: <path>`, and `*** Move to: <path>`.
PATCHED = re.compile(r'^\*\*\* (?:(?:Add|Update|Delete) File|Move to):\s*(.+?)\s*$', re.M)
# The variables naming a key file: the session's own, and the loop's where that is another.
KEY_FILES = ('OVERSEER_KEY_FILE', 'AGENTLOOP_LOOP_KEY_FILE')
# What stands between the words of a command given as a list: `["git", "push"]`.
LISTED = re.compile(r'''[\s"',\[\]()]+''')


def names_the_key(text):
    """Whether text names an agents' key: its file, by its path or its name, or the variable that
    says where it is - which a shell would turn into the path past any check of the path itself."""
    text = str(text).replace('\\', '/').lower()
    for name in KEY_FILES:
        key = os.environ.get(name, '').replace('\\', '/').lower()
        if name.lower() in text or key and (key in text or key.rsplit('/', 1)[-1] in text):
            return True
    return False


def check_command(command):
    """Refuses a command, or any text that may be run as one, for what it holds."""
    hit = GIT.search(command)
    if hit:
        refuse(f'git {hit.group(1).lower()} is not for the agent: the loop commits each session itself, and nothing is pushed.')
    if ENV.search(command):
        refuse('.env files are not to be read or touched - they hold secrets.')
    if names_the_key(command):
        refuse('the agents\' key is not to be read: tracker.py reaches the server with it - use tracker.py.')
    hit = BREW.search(command) if os.environ.get('AGENTLOOP_BREW') == '1' else None
    if hit:
        refuse(f'brew {hit.group(1)} is not for the agent: add the tool to the project\'s Brewfile and run '
               'brew bundle install --no-upgrade --file=<that Brewfile>.')


def check_path(path, what='read'):
    if ENV.search(path):
        refuse(f'.env files are not to be {what} - they hold secrets.')
    if names_the_key(path):
        refuse('the agents\' key is not to be read: tracker.py reaches the server with it - use tracker.py.')


def texts(given):
    """Every text in an MCP call's arguments, however deep, its keys among them."""
    if isinstance(given, str):
        yield given
    elif isinstance(given, dict):
        for key, value in given.items():
            yield str(key)
            yield from texts(value)
    elif isinstance(given, list):
        # A command may be given as its words.
        if given and all(isinstance(x, str) for x in given):
            yield ' '.join(given)
        for value in given:
            yield from texts(value)


def check(tool, given):
    if tool in ('Bash', 'PowerShell'):
        check_command(str(given.get('command', '')))
    elif tool == 'apply_patch':
        # Only the files it names: what it writes in them may well speak of git push, as a file
        # Claude writes may.
        for path in PATCHED.findall(str(given.get('command', ''))):
            check_path(path, 'touched')
    elif tool.startswith('mcp__'):
        for text in texts(given):
            check_command(text)
            # And as the words of a list in a program: subprocess.run(["git", "push"]).
            check_command(LISTED.sub(' ', text))
    else:
        for key in ('file_path', 'path', 'glob', 'notebook_path', 'pattern'):
            if ENV.search(str(given.get(key, ''))) and key != 'pattern':
                refuse('.env files are not to be read - they hold secrets.')
            if names_the_key(given.get(key, '')):
                refuse('the agents\' key is not to be read: tracker.py reaches the server with it - use tracker.py.')


def main(argv):
    # Anything that goes wrong is refused rather than waved through: a guard that fails open guards
    # nothing, and a hook's exit code of 1 stops no call.
    try:
        call = json.loads(sys.stdin.buffer.read().decode('utf-8', 'replace'))
        tool = str(call.get('tool_name') or '')
        given = call.get('tool_input') or {}
        if not isinstance(given, dict):
            given = {'command': given}
    except Exception:
        refuse('the guard could not read this tool call, so it is refused.')
    if '--no-tools' in argv:
        refuse('this call only answers: it has no tools.')
    try:
        check(tool, given)
        if '--marks' in argv:
            # A file for each, not a line in one: calls made at once would write over each other.
            handle, _ = tempfile.mkstemp(prefix='command-' if tool == 'Bash' else 'call-', dir=argv[argv.index('--marks') + 1])
            os.close(handle)
    except Exception as error:
        refuse(f'the guard failed on this tool call ({type(error).__name__}), so it is refused.')


def refuse(reason):
    print(reason, file=sys.stderr)
    sys.exit(2)


if __name__ == '__main__':
    main(sys.argv[1:])
