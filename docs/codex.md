# A worker on Codex

A worker can run its sessions on OpenAI's Codex CLI instead of Claude Code: on OpenAI's models, or on
another provider's through Codex. This guide sets one up for one kind of work - 3D modelling in
Blender is the example - while the other loops go on as before. What each setting does in full is in
[settings.md](settings.md), under "A Codex worker" and "A Codex session's guard".

Tried on Windows with Codex 0.178.0 and Blender 5.2, against a made-up model. On Linux, Codex
and the guard were tried in the container image with 0.179.0, without Blender. macOS is untried.

## Codex and its login

```sh
npm i -g @openai/codex
codex login                # a ChatGPT plan; or use an API key, below
```

The login is kept in Codex's folder, `~/.codex`. A worker can have a folder of its own, with its own
login, models and MCP servers: name the folder when you add the worker, then log in with the command
that the worker's card, or `agentloop accounts login <worker>`, gives.

On a Linux machine with no display, such as a server or a container, that command is `codex login
--device-auth`, which gives an address and a code to enter on any machine. Device code login has to
be allowed first, in ChatGPT's security settings. [container.md](container.md), "Codex", has the
whole of it for the container image, which installs Codex by itself.

To pay per use with an API key instead, put the key in an environment variable where `agentloop`
runs. In the worker's **Edit**, set **signs in with** to an API key and **variable** to that
variable's name. The key itself never goes in the settings.

## The worker

1. **An Overseer account of its own.** Make one for this worker, share the tracker with it to edit,
   and make a key signed in as it. The README's "Being handed a project" says how (steps 2 and 3).
   Items are assigned to this account, so the account your other loops use will not do.
2. **Add the worker.** On **This machine**, under **Workers**: if `~/.codex` is listed as found, press
   **Add as codex**. Otherwise choose **runs on: Codex**, give the folder, and **Add a worker**. In a
   terminal: `agentloop accounts add default --engine codex`.
3. **Edit** it:
   - **a server**: tick it, give the server's address, paste the new account's key and **Save key**;
   - **assigned items only**: tick it. Its loops then take only the items for its account, by their
     `for` column or a mention. Without it they take items for no one too;
   - **routes**: this worker's own model and effort for each kind of session, offered Codex's models:
     Astra 6.3, Sol 6.2, Terra 6.1 and Luna 6. To set them for every Codex worker at once, use the run
     setting **codexRoutes** instead, under **Run settings for every loop here** on **This machine**, or in a project's or a
     loop's settings; a worker's own go over it. With no model in either, Codex uses its own default.
     The project's `opus` and `sonnet` are never passed to Codex;
   - **prices**: dollars per million tokens, a model a line. Without them a session shows its tokens
     and a cost of 0, since Codex does not report a cost;
   - **extra usage**: leave it unticked, and a session ends once the plan's allowance is used up,
     rather than spend the account's credits. It is resumed after the reset.
4. **Check it**, with no model call: `agentloop check-usage <worker>` asks an account on a ChatGPT plan
   how much of its allowance is used.
5. **Add a loop** on the project with this worker: **Add from a tracker**. If another loop works the
   same project, give this one clones of its own: two loops cannot share a repository's folder.
   A loop whose worker is `auto` leaves a Codex worker out unless the run setting **autoWorkers**
   sets it to `include`, or to `force` to spend its weekly allowance first ([settings.md](settings.md),
   "The auto worker").

An item is this worker's once its `for` column names the worker's account. An item you add on the
page starts flagged `manual`, which keeps every loop off it: take that flag off. Flag it `review` if
you want to look at the result before it closes; a model usually needs that.

## What Codex reads

- **The same guide and description** as a Claude session gets, with a part on Codex's own tools.
- **`AGENTS.md`** in the repository. It does not read `CLAUDE.md` unless its `config.toml` says so, at
  the top: `project_doc_fallback_filenames = ["CLAUDE.md"]`. That is used where there is no `AGENTS.md`.
- **`config.toml`** in the worker's Codex folder: yours to write, and never changed by AgentLoop. The
  MCP servers and providers below go there. AgentLoop writes a file beside it for each loop,
  `agentloop-<loop>.config.toml`, before every session: leave that one alone.

## Blender, over MCP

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

3. Add it to the worker's `config.toml`, with the path of your Blender:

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
copy it starts itself. Two modelling loops at once need a port each, so a worker and a Codex folder
each.

Running `codex` by hand, you may be asked to approve each call. `default_tools_approval_mode =
"approve"`, in the same table, approves them all. A loop's sessions do not need it.

## Telling it how to model

Put the project's modelling rules in the text of a tag. A session on an item with that tag is given
the text; the others never see it. On the tracker's **Definition** tab add a tag, `modelling`, and
write under its note button. An example to copy, with your own paths and numbers:

```markdown
Make the model in Blender 5.2, through the `blender` MCP server.

- **Start your own copy,** with no window, as a command you leave running:
  `"C:/Program Files/Blender Foundation/Blender 5.2/blender.exe" --online-mode --background --command blender_mcp --port 9877`
  (in PowerShell, `& ` before it). Give it a few seconds, then try a call. If the port is taken,
  stop and ask: never use, or end, a Blender you did not start.
- **Save** the scene as `art/<name>.blend` and export `art/<name>.glb`, with absolute paths. Both are
  committed. Delete the `.blend1` backups.
- **Scale:** 1 unit is 1 metre, the real size. Z up, the front towards -Y, the origin on the
  floor under the middle. Apply scale and rotation before the export.
- **Budget:** up to 5,000 triangles for a prop, counted after modifiers. Name every object, mesh and
  material.
- **Check by rendering.** There is no window, so screenshots do not work. Render the front, the side
  and a three-quarter view into the scratch folder, open each image and compare it with what was
  asked: parts that float or cut through each other, proportions, normals facing in. Fix and render
  again until nothing is wrong.
- **In the testing comment** attach the renders (`tracker.py attach`), with the triangle count and the
  size in metres.
- **At the end,** once all is saved, close the copy you started by running
  `import os; os._exit(0)` in it. That call reports a lost connection, which is expected.
```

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
enough. In the worker's `config.toml`, the first two lines above every `[table]`:

```toml
model = "<the model, as the provider names it>"
model_provider = "local"

[model_providers.local]
name = "Ollama on this machine"
base_url = "http://localhost:11434/v1"
wire_api = "responses"
# env_key = "MY_PROVIDER_KEY"   # the variable holding the key, for a provider that needs one
```

Leave the model out of the worker's **routes**, or name the provider's there too. Give such a worker a
Codex folder of its own. Its card may say that it is not logged in: **Start anyway** is right for a
provider that needs no OpenAI login.

This form was tried only against a made-up model on this machine, not with Ollama. A session's guide is
long and asks for many steps in order, and a small open model may lose its way in it: try it on a
small item flagged `review`, and give a local model a large context.
