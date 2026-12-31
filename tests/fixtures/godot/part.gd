extends "res://addons/agentloop_feedback/contributor.gd"


func has_words() -> bool:
	return true


func collect() -> Dictionary:
	return {"text": "The state: `tracker.py fetch {{state.txt.gz}}`", "files": [
		{"name": "state.txt.gz", "data": "as it was".to_utf8_buffer().compress(FileAccess.COMPRESSION_GZIP)},
	]}
