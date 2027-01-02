# Feedback from inside a Godot game

A Godot plugin that files a report into a project's tracker while you play. Press **F9**: the game
pauses and an overlay opens with a picture of what was on the screen. Say what is wrong, typed or
as a voice message, draw on the picture with the pen, the arrow or the circle, point at nodes in it,
tick what else is to go with it, and press Send. The game goes on at once, and the report is sent
behind it. A loop then files it as an item, as it does any quick-add request on the tracker's page.

It is plain GDScript, for Godot 4.5 and later. It is kept in `godot/addons/agentloop_feedback` of
this repository. Before Godot 4.7, a game that quits while a report is being prepared may print
`resources still in use at exit`. That is harmless.

## Setting it up

1. Copy the folder `godot/addons/agentloop_feedback` into the game's `addons` folder.
2. In the editor, turn it on under Project > Project Settings > Plugins. This adds the autoload
   `AgentLoopFeedback`.
3. In Project Settings > General, under Agentloop Feedback, set **Tracker** to the tracker's
   document, such as `alice/projects/game.os`. **Hotkey** is there too: `F9`, or `Ctrl+Shift+B`; and
   two for the game's own state, see [The moment itself](#the-moment-itself).
4. Start the game and press the hotkey. The first time, the overlay asks for two things, which it
   keeps for every project on this machine:
   - the Overseer server's address;
   - the full path of a file that holds your key, and nothing else.
5. For voice messages, see below: the project has to allow the microphone.

The settings in step 3 are the project's, and are committed with it. Those in step 4 are yours, and
are kept outside it, in `agentloop-feedback/settings.cfg` in your user's configuration folder.

## The key

The plugin keeps the path of the key's file, never the key. Keep that file outside the project, and
use an `https://` address: over `http://` the key can be read on the way.

A key can do whatever its account can. An account that shares only the trackers, with the right to
edit them, is safer than your own. The report is filed as from the key's account.

## Voice messages

Press **Record voice**, speak, and press **Stop**, or Send at once. You can listen to it, discard it or
record it again. It stops by itself at eight minutes.

- **The microphone:** Godot opens it only where the project says so. The editor offers that when you
  turn the plugin on, and later under Project > Tools > AgentLoop Feedback: Turn On Voice Messages. It
  sets `audio/driver/enable_input.editor` in `project.godot`, which holds for games started from the
  editor's program and not for exported ones. Start the game again after it.
- **On a Mac,** the system may ask for the microphone as soon as the game starts.
- **ffmpeg:** install it. With it a recording is Opus in WebM, about 230 KB a minute; without it, WAV
  at about 1.9 MB a minute. The tracker's folder is usually kept in git, so that size stays for good.
  The plugin looks for `ffmpeg` on the `PATH`, then in `/opt/homebrew/bin` and `/usr/local/bin`; for
  another place, give its full path in the overlay's Settings.
- **What becomes of it:** the report marks the sound for transcription, and a loop whose `transcribe`
  setting names an engine writes it down before it files the report. A
  recording stays on your machine until it is sent or discarded, also when the game stops before that: see
  [Sending behind the game](#sending-behind-the-game).

## Pointing at nodes

Take the **Pick** tool and click on something in the picture. The overlay lists the nodes at that
point, the nearest first; the mouse over one outlines it. Tick those you mean, and click elsewhere for
more: what is ticked stays.

- **What it finds:** 3D things that are drawn, with or without a collision shape; controls, sprites,
  polygons and tiles; and the same inside a `SubViewportContainer` or a dialog of the game's.
- **3D goes by the box around each thing,** so an empty corner of a box counts too. Of a `MultiMesh` it
  finds the single instance. Boxes that hold the camera, as a room's does, come last.
- **What it leaves out:** what only a script's `_draw()` draws on a `Node2D`, and a viewport shown any
  other way, such as a screen on a mesh.

## The moment itself

Two files can go with a report, for the game as it was when you pressed the hotkey: tick **Tree** and **State**
under Attach.

**The scene tree,** `tree.json.gz`, needs nothing from the game. It has every node, one a line: path, class,
scene file, script, whether it shows, groups, where it is in the world, its script variables and the
properties that differ from a new node's. It is for reading: no scene can be opened from it. Objects are
named and not followed, lists end after 20 entries, and the whole at about 4 MB; what was cut says so.
Reading runs the getters of the variables. A scene of 4,400 nodes took just under a second in a debug build,
before the overlay opened.

**The game's own state,** `state.json.gz`, is there where the game can give it, and is what the moment
can be opened from again. Either:

- set **State Function**, under Agentloop Feedback in the Project Settings, to a static function:
  `res://report.gd:state_of`. It is called with the current scene;
- or leave that empty, and give the current scene a method `state()` without arguments.

It returns text, which is sent as it is, or plain data - dictionaries, lists, numbers, texts - which is sent
as JSON with every digit. It is called before the game is paused, and must not wait for anything with
`await`. If it fails, the report says why and goes all the same. Started from the editor, a script error
stops the game in the debugger first: press Continue.

To make the state worth having, write a `restore()` beside each `state()`:

```gdscript
func state() -> Dictionary:
	return {"level": level, "player": [player.position.x, player.position.y], "seed": str(random.seed)}


func restore(saved: Dictionary) -> void:
	level = int(saved["level"])
	player.position = Vector2(saved["player"][0], saved["player"][1])
	random.seed = str(saved["seed"]).to_int()
```

JSON knows no vectors, and gives every number back as a float. One above 2^53, as a seed may be, loses digits
on the way: write such a number as text.

Then write a script that opens the scene, reads the file, calls `restore()` and saves a picture, and set
**Restore Command** to how it is called, such as `tools/replay.sh <state> <picture.png>`. The report gives
that command to whoever works on it; the plugin itself never runs it.

## What is sent

By itself, a report is what you typed, the voice message and the nodes you picked:

- Each node you ticked: its path, class, scene file, script, groups, transform and first few script
  variables. All its script variables, long ones cut short, are in a file, `picked.json.gz`. Reading
  them runs their getters.

Everything else is sent only if ticked under **Attach**, above Send; the mouse over a box says what it holds.

- **Screenshot:** the picture, as a WebP, a fifth the size of PNG.
- **Drawing:** the picture with what you drew on it. Your first stroke, even a dot, ticks it, and you can
  untick it again. Undoing all you drew unticks it.
- **Log:** the engine's last errors before you pressed the hotkey. A file, `log.txt.gz`, has the last 200
  different errors and warnings with stack traces, and the last 200 lines that the game printed. A game
  that prints secrets sends them with it.
- **Tree** and **State:** the scene tree and the game's own state, as above. State is there only where the
  game gives one. What a variable holds is sent, secrets too.
- **System:** the scene, the commit the game was started from and whether files had changed since, the
  engine, the system, the graphics card and the window's size. Without it, whoever works on the report is not
  told which commit or scene it is about.

Every box is off at first. The choices are kept as you make them, for every project on your machine, but for
Drawing, which starts off in each report. The moment is still taken whole at the hotkey, so that you can change
your mind in the overlay: leaving the scene tree unticked does not make the overlay open sooner.

The commit is read with `git` as the game starts. A script that starts the game can give it instead,
in the environment variable `GAME_REVISION`: `<commit>`, or `<commit> + local changes`.

The request goes last, after its files, so that no loop picks up half a report.

## Sending behind the game

Send closes the overlay and resumes the game in the same moment. You can play on, and send more reports
while one is still on its way: they go into the tracker one after another, in the order you sent them.
Nothing is shown when all goes well.

What can be known at once is said before the overlay closes: that there are no words, no key, no tracker,
or that the microphone gave no sound.

**When a report cannot be sent,** a window pauses the game and says which one and why, with its words and
the settings to correct. Those behind it wait, to keep the order.

- **Try again** sends only what is missing, and never files a report twice. It is not tried again by itself.
- **Later,** or Escape, goes back to the game. The report is tried again when you send the next one, or
  when the game starts again. To see the window before that, press the hotkey and Cancel.
- **Throw away** gives the report up, at a second press, and goes on with the next.

If you are writing another report just then, the overlay says it in a line instead, and the window comes up
if you cancel.

**When the game stops first,** a report still on its way, or left for later, is not lost. It is kept on your
machine, and sent behind the game when you next start it, before any new one.

- **Where:** in `agentloop_feedback/outbox` in the game's user data folder (Project > Open User Data Folder in the
  editor), with its words, pictures, recording and files, until it is in the tracker or thrown away. Neither the
  key nor the server's address is there. Deleting the folder gives up what is in it.
- **After the editor's Stop** or a crash, it can take up to half a minute until the next game sends them: it first
  makes sure that the other no longer runs, as two games of one project may be open at once.
- **Not covered:** the second or so after Send in which pictures and sound are made small. If the game stops
  then, that report is lost.
- **One that cannot be read** is set aside there as `.damaged`, with a warning in the output.

## Good to know

- **Keys:** Ctrl+Enter sends, or Cmd+Enter on a Mac. Escape closes, and asks first if something
  would be lost.
- **The game's own dialogs:** the hotkey works while one is open, and the dialog has the keyboard back
  afterwards. One that is a window of the system's own is not in the picture, which is of the game's
  main window.
- **Exported games:** the plugin does nothing in them.
- **A crash or a breakpoint:** the overlay is part of the running game, so it cannot open then.
- **A low-resolution game scaled up** (stretch mode `viewport`): the overlay is a window of its own.

## Adding a part

A report is a list of parts, each with a section of text and any files. Extend `contributor.gd`,
whose comments say what each function is for, and give it to the autoload:

```gdscript
AgentLoopFeedback.add_contributor(preload("res://my_part.gd").new())
```

The game goes on while `collect()` waits for something, and the hotkey may be pressed for the next report. So it
must take what it needs into local variables before its first `await`. What can be found wrong at once is
better said by `problem()`, which keeps the overlay open.

To have it sent only when ticked under Attach, return a key and a label from its `choices()`, and leave it out
of `collect()` when the autoload's `settings.attaches(key)` is false. Its box is off until it is ticked. Keep
the label short, as the boxes share a line, and say the rest in `choice_tooltips()`, by the same key.

## Its tests

`tests/test_godot_feedback.py` runs the plugin in a small project, `tests/fixtures/godot`. It needs
`AGENTLOOP_GODOT`, the path of a Godot program, beside `AGENTLOOP_OVERSEER_SERVER`, and `ffmpeg` for
one of them. CI runs it on the official builds of Godot 4.5 and of the newest stable version.
