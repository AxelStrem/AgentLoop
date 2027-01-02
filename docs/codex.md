# Codex accounts

A loop can run sessions on OpenAI's Codex CLI as well as on Claude Code: on OpenAI's models, or on
another provider's through Codex. This guide adds a Codex account and gives it some of a worker's work
beside Claude. What each setting does in full is in [settings.md](settings.md), under "A Codex
account", "How an item gets its account" and "A Codex session's guard".

Tried on Windows with Codex 0.178.0 and Blender 5.2, against a made-up model. On Linux, Codex
and the guard were tried in the container image with 0.179.0, without Blender. macOS is untried.

## Codex and its login

```sh
npm i -g @openai/codex
codex login                # a ChatGPT plan; or use an API key, below
```

On Windows, run that in a terminal that is **not** run as administrator: a login made as administrator
cannot be renewed when it expires ([settings.md](settings.md), "An account to be signed in to again").

The login is kept in Codex's folder, `~/.codex`. An account can have a folder of its own, with its
own login, models and MCP servers: name the folder when you add the account, then log in with the
command that the account's card, or `agentloop accounts login <account>`, gives.

On a Linux machine with no display, such as a server or a container, that command is `codex login
--device-auth`, which gives an address and a code to enter on any machine. Device code login has to
be allowed first, in ChatGPT's security settings. [container.md](container.md), "Codex", has the
whole of it for the container image, which installs Codex by itself.

To pay per use with an API key instead, put the key in an environment variable where `agentloop`
runs. In the account's **Edit**, set **signs in with** to an API key and **variable** to that
variable's name. The key itself never goes in the settings.

## The account and the work

1. **Add the account.** On **This machine**, under **Accounts**: if `~/.codex` is listed as found, press
   **Add as codex**. Otherwise press **Add an account**, choose **runs on: Codex** and give the folder.
   Under **used by**, choose the worker that may use it. In a terminal:
   `agentloop accounts add default --engine codex --worker main`.
2. **Edit the account** if it needs it:
   - **prices**: dollars per million tokens, a model a line. Without them a session shows its tokens
     and a cost of 0, since Codex does not report a cost;
   - **extra usage**: leave it unticked, and a session ends once the plan's allowance is used up,
     rather than spend the account's credits. It is resumed after the reset.
3. **Check it**, with no model call: `agentloop check-usage <account>` asks an account on a ChatGPT plan
   how much of its allowance is used.
4. **Give it work**, in the worker's **Edit**, or a loop's for that loop alone. Here `low` items are
   built on Codex, and on Claude when no Codex account can take them; the other rows are left out of
   the example:

   ```json
   {"name": "main", "accounts": ["claude-a", "codex-a"],
    "overseer": {"server": "https://overseer.example.com", "keyFile": "~/.overseer/agents.key"},
    "work": {
      "triage": [{"engine": "claude"}],
      "low": [{"engine": "codex", "model": "gpt-6.2-sol", "effort": "medium"},
              {"engine": "claude", "priority": 2}]}}
   ```

   The page offers Codex's models in a Codex choice: Astra 6.3, Sol 6.2, Terra 6.1 and Luna 6. A
   choice with no model takes the project's `codexRoutes`, and with none there Codex uses its own
   default. The project's `opus` and `sonnet` are never passed to Codex. Keep `triage` on the account
   that builds most of the larger items: a build on another one reads the code again.

### A worker for one kind of work

Modelling, say, can go to Codex alone, on a worker of its own, while the other loops go on as before:

1. **An Overseer account of its own.** Make one for this worker, share the tracker with it to edit,
   and make a key signed in as it. The README's "Being handed a project" says how (steps 2 and 3).
   Items are assigned to this account, so for a loop of its own the account your other loops use will
   not do. The sharing entry needs both `edit` and `read_source` ticked.
2. **Add the worker**, under **Workers**: tick the Codex account alone, and put each row of work on
   Codex.
3. **Edit** it: **a server**, with the server's address and the new account's key (**Save key**), and
   **assigned items only**, ticked, so that its loops take only the items for its account, by their
   `for` column or a mention.
4. **Add a loop** on the project with this worker: **Add from a tracker**. If another loop works the
   same project, give this one clones of its own: two loops cannot share a repository's folder.

An item is this worker's once its `for` column names the worker's Overseer account. An item you add on
the page starts flagged `manual`, which keeps every loop off it: take that flag off. Flag it `review`
if you want to look at the result before it closes; a model usually needs that.

Items of one tag can go to Codex in a loop that also has Claude: see "Which items an account may take,
by their tags" in [settings.md](settings.md).

## What Codex reads

- **The same guide and description** as a Claude session gets, with a part on Codex's own tools.
- **`AGENTS.md`** in the repository. It does not read `CLAUDE.md` unless its `config.toml` says so, at
  the top: `project_doc_fallback_filenames = ["CLAUDE.md"]`. That is used where there is no `AGENTS.md`.
- **`config.toml`** in the account's Codex folder: yours to write, and never changed by AgentLoop. The
  MCP servers and providers below go there. AgentLoop writes a file beside it for each loop,
  `agentloop-<loop>.config.toml`, before every session: leave that one alone.

## Blender, over MCP

For modelling, [`blender.py`](blender.md) needs none of this: it gives each session of any account a
Blender of its own. Set the server up as below if you would rather have its tools, or as an example
of any other server.

Codex starts the MCP servers its `config.toml` names, and AgentLoop needs no setting for them. Other
servers are set up the same way as Blender's own, from
[Blender Lab](https://www.blender.org/lab/mcp-server/). That one has two halves: an add-on inside
Blender (5.1 or newer), and a program that Codex starts.

1. In Blender's preferences, allow online access and add the extension repository
   `https://lab.blender.org/`. Install **MCP** from it, enable it, and save the preferences.
2. Install the program (needs [uv](https://docs.astral.sh/uv/) and git; the download takes minutes):

   ```sh
   uv tool install "git+https://projects.blender.org/lab/blender_mcp.git#subdirectory=mcp"
   ```

3. Add it to the account's `config.toml`, with the path of your Blender:

   ```toml
   [mcp_servers.blender]
   command = "blender-mcp"
   env = { BLENDER_PATH = "C:/Program Files/Blender Foundation/Blender 5.2/blender.exe", BLENDER_MCP_PORT = "9877" }
   required = true
   startup_timeout_sec = 60
   tool_timeout_sec = 300
   ```

`required` has a session wait for the server, and not start at all without it. Left out, a session
begins at once, at first with no Blender tools, and goes on without them if the server fails.

**The port keeps sessions out of your own Blender.** With the add-on enabled, a Blender you open
listens on 9876, and a session on that port would work in your open file. On 9877 it reaches only the
copy it starts itself. Two modelling loops at once need a port each, so a Codex account and folder
each.

Running `codex` by hand, you may be asked to approve each call. `default_tools_approval_mode =
"approve"`, in the same table, approves them all. A loop's sessions do not need it.

## What the guard does not see

Codex's own sandbox and approvals are off in a session, as Claude's are. AgentLoop's guard checks each
command, patch and MCP call for a commit, a push, a `.env` file or the agents' key, and a session in
which the guard did not run is ended. Two things get past it:

- **Python sent to Blender** runs as it is, with all you may do on this machine. The guard looks
  through its text for the things above, and for nothing else.
- **Text typed into a running program** is not looked at. A session that left a shell or a Blender
  console running can type anything into it. Sessions are told not to, and nothing enforces it.

So keep nothing open or unsaved that a session could reach.

## Other providers and open models (experimental)

Codex can use any provider that speaks OpenAI's Responses API; the older Chat Completions API is not
enough. In the account's `config.toml`, the first two lines above every `[table]`:

```toml
model = "<the model, as the provider names it>"
model_provider = "local"

[model_providers.local]
name = "Ollama on this machine"
base_url = "http://localhost:11434/v1"
wire_api = "responses"
# env_key = "MY_PROVIDER_KEY"   # the variable holding the key, for a provider that needs one
```

Leave the model out of the choices for such an account, or name the provider's there too. Give it a
Codex folder of its own. Its card may say that it is not logged in: **Start anyway** is right for a
provider that needs no OpenAI login.

This form was tried only against a made-up model on this machine, not with Ollama. A session's guide is
long and asks for many steps in order, and a small open model may lose its way in it: try it on a
small item flagged `review`, and give a local model a large context.
