## On Windows

Your commands run in PowerShell - Windows PowerShell 5.1, unless the start of the session names
another. There is no Git Bash tool, so write PowerShell, not sh:

- **No `&&` or `||`.** Chain with `;`, or with `; if ($?) { ... }` when the second may run only
  after the first succeeded.
- **No heredocs** (`<<EOF`). Write a file with `apply_patch`, and give a program its path.
- **A quoted program path needs `&` in front:** `& "C:/Program Files/Git/bin/git.exe" status`.
  Without it PowerShell only prints the text.
- **Variables** are `$env:AGENT_SCRATCH`, not `$AGENT_SCRATCH`, and one is set by
  a statement of its own before the command: `$env:NAME = 'value'; program`.
- **Quoting.** In double quotes `$` and the backtick mean something; in single quotes nothing does.
  An `@<path>` argument is quoted, since a bare `@` is PowerShell's own: `--note '@C:/path/note.md'`.
- **`2>&1` on a program** turns each line it writes to stderr into an error, though it succeeded:
  leave it off, and go by `$LASTEXITCODE`.
- **Files written by `>` or `Set-Content`** are not plain UTF-8. Write text others will read with
  `apply_patch`.
- **Paths** with forward slashes, `C:/src/...`, work in PowerShell and in every program.
