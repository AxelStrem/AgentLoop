# Modelling in Blender

`blender.py`, one of the app's tools, gives a session a Blender with no window that stays open between
its calls. The session sends it Python scripts, and the scene is there for the next one:

```sh
python blender.py start            # or start <file.blend>
python blender.py run part.py      # as often as needed; `-` reads the script from stdin
python blender.py stop
```

- **Each session has its own,** on a free port, kept track of in its scratch folder. Any number of
  loops can model at once, on Claude or Codex, and none reaches a Blender you have open.
- **One left behind ends by itself:** after an hour with nothing run in it (`BLENDER_IDLE` in seconds
  sets another time), or when its file `blender.json` is gone from the scratch folder.
- **Python sent to Blender runs as it is,** with all you may do on this machine. The guard does not
  look into the scripts.

## Setting it up

Once for a machine, with Blender 5.1 or newer: in its preferences, allow online access and add the
extension repository `https://lab.blender.org/`. Install **MCP** from it, enable it, and save the
preferences. `blender.py` talks to that add-on; the MCP server program is not needed, and no account
needs a setting.

It takes the newest Blender in its usual folder. The variable `BLENDER` names another.

## Telling it how to model

Put the project's modelling rules in the text of a tag. A session on an item with that tag is given
the text; the others never see it. On the tracker's **Definition** tab add a tag, `modelling`, and
write under its note button. An example to copy, with your own paths and numbers:

```markdown
Make the model in Blender with `blender.py`, in the app's tools folder beside `tracker.py`. It gives
you a Blender of your own with no window, open until you stop it; `blender.py --help` says the rest.

- **Work in steps:** `blender.py start`, then `blender.py run <script.py>` as often as you need. The
  scene stays between runs, so build a part, look at it, and go on from there. Keep the scripts in the
  scratch folder. Never use, or end, a Blender you did not start.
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
- **At the end,** once all is saved, run `blender.py stop`.
```

Which accounts take the items with that tag is `accountTags`' to say: see "Which items an account may
take, by their tags" in [settings.md](settings.md).
