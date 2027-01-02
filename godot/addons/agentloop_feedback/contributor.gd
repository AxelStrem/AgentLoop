extends RefCounted
## One part of a report. feedback.gd holds an ordered list of these, and each gives a section of the text and any
## files. To add a part, extend this and hand it to feedback.gd's add_contributor().


## The hotkey was pressed: take from the game what must be of this moment. The overlay is not there yet, and the
## game is not paused yet. Forget whatever an earlier report held.
func capture(_feedback: Node) -> void:
	pass


## A control for the overlay's side column, or null. It is freed with the overlay.
func controls(_overlay: Window) -> Control:
	return null


## What of it the person may add, each with a checkbox in the overlay: a key of its own among all parts, and its label,
## short enough for several to share a line. A box is off until it is ticked, and the choice is kept between reports.
## collect() asks the settings' attaches(key) and leaves out what is off.
func choices() -> Dictionary[String, String]:
	return {}


## What the mouse over such a checkbox says, by the same keys. A key without one here says nothing.
func choice_tooltips() -> Dictionary[String, String]:
	return {}


## Whether it says enough for a report without typed words, as a recording does.
func has_words() -> bool:
	return false


## Whether closing the overlay would throw something away, so that it asks first.
func has_work() -> bool:
	return has_words()


## What keeps the report from being sent as it is, as a sentence, or "". It is asked as Send is pressed, before anything
## is collected, and the overlay stays open and says it. It cannot await.
func problem() -> String:
	return ""


## Its section, once a report, as it is sent. It may await, and the game goes on meanwhile: so it must take all it needs
## into local variables before its first await, as capture() may come for the next report after that. What takes long
## belongs in a thread, as in background.gd.
## `text` is markdown, where {{name}} stands for the path that the tracker keeps the file of that name at. Each of
## `files` is {"name", "data": PackedByteArray} for a plain file beside the tracker, and has "mime" too for a picture
## (image/...) or a sound (audio/...), which a comment can show.
## {"error": a sentence} instead holds the report back: a window says why, and offers to send it without this part.
func collect() -> Dictionary:
	return {"text": "", "files": []}
