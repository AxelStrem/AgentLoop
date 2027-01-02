extends VBoxContainer
## The developer's own settings, to be typed in: where the server is, where the key is, and ffmpeg.

const Settings = preload("settings.gd")

var server_field: LineEdit = LineEdit.new()
var key_file_field: LineEdit = LineEdit.new()
var ffmpeg_field: LineEdit = LineEdit.new()

var _settings: Settings


func setup(settings: Settings) -> void:
	_settings = settings
	server_field.text = settings.server
	server_field.placeholder_text = "https://..."
	key_file_field.text = settings.key_file
	key_file_field.placeholder_text = "the full path of a file"
	ffmpeg_field.text = settings.ffmpeg
	ffmpeg_field.placeholder_text = "found by itself in the usual places"
	for field: Array in [
		["The Overseer server's address", server_field], ["The file that holds your key", key_file_field],
		["The ffmpeg program, for voice messages", ffmpeg_field],
	]:
		var label: Label = Label.new()
		label.text = field[0]
		add_child(label)
		add_child(field[1])


func changed() -> bool:
	return server_field.text != _settings.server or key_file_field.text != _settings.key_file \
			or ffmpeg_field.text != _settings.ffmpeg


## Returns what is wrong with them, or "" once they are kept.
func keep() -> String:
	return _settings.keep(server_field.text, key_file_field.text, ffmpeg_field.text)
