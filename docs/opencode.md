# A worker on OpenCode Go

An experiment: a worker can run its sessions on the models of an [OpenCode Go](https://opencode.ai/docs/go/)
subscription - GLM, Kimi, DeepSeek, Qwen, MiniMax and others - beside your Claude and Codex workers.
The sessions run in OpenAI's Codex CLI, with Go in the place of OpenAI. The `opencode` program itself is
not used and need not be installed. What each setting does in full is in [settings.md](settings.md),
under "An OpenCode Go worker".

Tried on Linux with codex-cli 0.180.0, on small tasks of a file and a command each. Windows and macOS
are untried, and so are a whole session on a tracker's item and reaching one of Go's limits.

## Setting one up

1. **Install Codex**, 0.180.0 or newer: `npm i -g @openai/codex`. It needs no login for this. In the
   container, set `AGENTLOOP_CODEX=1` ([container.md](container.md), "Codex").
2. **Give AgentLoop the key.** Make an API key on [OpenCode's console](https://opencode.ai/console), in
   the workspace that has the Go subscription, and put it in an environment variable where `agentloop`
   runs: `OPENCODE_API_KEY`, or any other name. The key itself never goes in the settings.
3. **Add the worker.** On **This machine**, under **Workers**, choose **runs on: OpenCode Go** and **Add a
   worker**, with the folder left empty. In a terminal: `agentloop accounts add default --engine opencode`.
4. **Edit** it:
   - **signs in with**: for a variable other than `OPENCODE_API_KEY`, choose an API key in another
     variable, and name it under **variable**. The card then says `logged in (API key, Go)`;
   - **a server**: Overseer's address and a key file, as for any worker;
   - **routes**: a model and effort for each kind of session, offered from Go's list. For every such
     worker at once, use the run setting **opencodeRoutes**. With neither, the model is `glm-5.3`;
   - **assigned items only**: tick it to choose the items it gets, if its server account is its own.
5. **Give a loop this worker** by its name. `auto` leaves it out unless the run setting **autoWorkers**
   says otherwise. Begin with a small item flagged `review`: a session's guide is long and asks for
   many steps in order, which some of these models may not follow.

## The models

`agentloop` asks Go for its list, at most once a day, and leaves out two kinds. Models with `contributor`
in their name are free because they train on what they are sent; they were not tried. `grok-4.7` refuses
one of the tools Codex offers it. Every other chat model on the list on 2026-12-30 did a small task.

The models come from different companies, which keep what they are sent for different times, and some
have limits on where they may be used. [Go's page](https://opencode.ai/docs/go/) says which: look a model
up there before giving it a private repository.

## Usage

Go has a 5-hour, a weekly and a monthly allowance, shared by all its models. The worker's card shows all
three, and **Check usage now** asks for them with no model call. When one runs out, the loop waits for
its reset and carries the session on, as on Claude. If **Use balance** is on in OpenCode's console, Go
would go on by spending your balance instead: a worker without **extra usage** ends the session then, and
waits.

## Resuming a session by hand

The command a loop shows for it needs the key: set `OPENCODE_API_KEY` in that terminal first.
