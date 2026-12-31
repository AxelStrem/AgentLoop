# Feedback from inside a Godot game

A Godot plugin that files a report into a project's tracker while you play. Press **F9**: the game
pauses and an overlay opens with a picture of what was on the screen. Say what is wrong, draw on
the picture with the pen, the arrow or the circle, and press Send. A loop then files the report as
an item, as it does any quick-add request on the tracker's page.

It is plain GDScript, for Godot 4.5 and later. It is kept in `godot/addons/agentloop_feedback` of
this repository.

## Setting it up

1. Copy the folder `godot/addons/agentloop_feedback` into the game's `addons` folder.
2. In the editor, turn it on under Project > Project Settings > Plugins. This adds the autoload
   `AgentLoopFeedback`.
3. In Project Settings > General, under Agentloop Feedback, set **Tracker** to the tracker's
   document, such as `alice/projects/game.os`. **Hotkey** is there too: `F9`, or `Ctrl+Shift+B`.
4. Start the game and press the hotkey. The first time, the overlay asks for two things, which it
   keeps for every project on this machine:
   - the Overseer server's address;
   - the full path of a file that holds your key, and nothing else.

The first two settings are the project's, and are committed with it. The last two are yours, and
are kept outside it, in `agentloop-feedback/settings.cfg` in your user's configuration folder.

## The key

The plugin keeps the path of the key's file, never the key. Keep that file outside the project, and
use an `https://` address: over `http://` the key can be read on the way.

A key can do whatever its account can. An account that shares only the trackers, with the right to
edit them, is safer than your own. The report is filed as from the key's account.

## What is sent

- What you typed.
- The picture, and the same with your drawing if you drew. Both are WebP, a fifth the size of PNG.
- The scene, the commit the game was started from and whether files had changed since, the engine,
  the system, the graphics card and the window's size.

The commit is read with `git` as the game starts. A script that starts the game can give it instead,
in the environment variable `GAME_REVISION`: `<commit>`, or `<commit> + local changes`.

The request goes last, after its files. If something fails, the overlay stays open and says what,
and sending again sends only what is missing.

## Good to know

- **Keys:** Ctrl+Enter sends, or Cmd+Enter on a Mac. Escape closes, and asks first if something
  would be lost.
- **Exported games:** the plugin does nothing in them.
- **A crash or a breakpoint:** the overlay is part of the running game, so it cannot open then.
- **A low-resolution game scaled up** (stretch mode `viewport`): the overlay is a window of its own.

## Adding a part

A report is a list of parts, each with a section of text and any files. Extend `contributor.gd`,
whose comments say what each function is for, and give it to the autoload:

```gdscript
AgentLoopFeedback.add_contributor(preload("res://my_part.gd").new())
```

## Its tests

`tests/test_godot_feedback.py` runs the plugin in a small project, `tests/fixtures/godot`. It needs
`AGENTLOOP_GODOT`, the path of a Godot program, beside `AGENTLOOP_OVERSEER_SERVER`. CI runs it on
the official builds of Godot 4.5 and of the newest stable version.
