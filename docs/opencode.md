# OpenCode Go accounts

An experiment: a loop can run sessions on the models of an [OpenCode Go](https://opencode.ai/docs/go/)
subscription - GLM, Kimi, DeepSeek, Qwen, MiniMax and others - beside your Claude and Codex accounts.
The sessions run in OpenAI's Codex CLI, with Go in the place of OpenAI. The `opencode` program itself is
not used and need not be installed. What each setting does in full is in [settings.md](settings.md),
under "An OpenCode Go account" and "How an item gets its account".

Tried on Linux with codex-cli 0.180.0, on small tasks of a file and a command each. Windows and macOS
are untried, and so are a whole session on a tracker's item and reaching one of Go's limits.

## Setting one up

1. **Install Codex**, 0.180.0 or newer: `npm i -g @openai/codex`. It needs no login for this. In the
   container, set `AGENTLOOP_CODEX=1` ([container.md](container.md), "Codex").
2. **Give AgentLoop the key.** Make an API key on [OpenCode's console](https://opencode.ai/console), in
   the workspace that has the Go subscription, and put it in an environment variable where `agentloop`
   runs: `OPENCODE_API_KEY`, or any other name. The key itself never goes in the settings.
3. **Add the account.** On **This machine**, under **Accounts**, press **Add an account**, choose **runs
   on: OpenCode Go**, leave the folder empty, and under **used by** choose the worker that may use it.
   In a terminal: `agentloop accounts add default --engine opencode --worker main`.
4. **For a variable other than `OPENCODE_API_KEY`**, **Edit** the account: under **signs in with**
   choose an API key in another variable, and name it under **variable**. The card then says
   `logged in (API key, Go)`.
5. **Give it work**, in the worker's **Edit**, or a loop's for that loop alone. Here `low` items go to
   Go, and to Claude when no Go account can take them; the other rows are left out of the example:

   ```json
   {"name": "main", "accounts": ["claude-a", "opencode-a"],
    "work": {
      "triage": [{"engine": "claude"}],
      "low": [{"engine": "opencode", "model": "glm-5.3"},
              {"engine": "claude", "priority": 2}]}}
   ```

   The page offers Go's list of models in an OpenCode Go choice. A choice with no model takes the
   project's `opencodeRoutes`, and with none there `glm-5.3`. Begin with a small item flagged `review`:
   a session's guide is long and asks for many steps in order, which some of these models may not
   follow.

## The models

`agentloop` asks Go for its list, at most once a day, and leaves out two kinds. Models with `contributor`
in their name are free because they train on what they are sent; they were not tried. `grok-4.7` refuses
one of the tools Codex offers it. Every other chat model on the list on 2026-12-30 did a small task.

The models come from different companies, which keep what they are sent for different times, and some
have limits on where they may be used. [Go's page](https://opencode.ai/docs/go/) says which: look a model
up there before giving it a private repository.

## Usage

Go has a 5-hour, a weekly and a monthly allowance, shared by all its models. The account's card shows
all three, and **Check usage now** asks for them with no model call. When one runs out, the loop goes on
with another account of the row where there is one, or else waits for its reset and carries the session
on, as on Claude. If **Use balance** is on in OpenCode's console, Go would go on by spending your balance
instead: an account without **extra usage** ends the session then, and waits.

## Resuming a session by hand

The command a loop shows for it needs the key: set `OPENCODE_API_KEY` in that terminal first.
