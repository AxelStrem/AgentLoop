## In Codex

The guide above is written for any agent program, and names some tools as another program has them.
In yours:

- **Editing a file** is `apply_patch`, and that is the "editor tool" to write a comment's text or a
  script with. It writes what you give it, where a shell would change quotes, backticks and `$`.
- **Opening an image** is `view_image`, with the path `tracker.py show` prints.
- **Long commands.** There is no `run_in_background`, and no limit of ten minutes. A command that
  has not ended when its call returns goes on running: the call gives its session id, and
  `write_stdin` with empty text waits for more of its output. Start a long test run that way, its
  output going to a log in the scratch folder too, and wait until it has ended: your final answer
  ends the session, and nothing is waited for after it.
- **The guard** looks at each command, patch and MCP call before it runs, and a refusal is final:
  do what its reason says, not the same thing in another form. It does not see what you type into
  a running command with `write_stdin`, so the rules are yours to keep there: never type into a
  shell or a program what the guard would refuse as a command - a git commit or push, reading a
  `.env` file or the agents' key.
- **Your final answer** is your last message. The COMMIT line, and NEXT or STOP_LOOP, go in it.
- Nobody reads along or answers: ask nothing in a message. What needs a person goes into the
  tracker, with `tracker.py ask`.
