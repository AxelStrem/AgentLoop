extends Node
## One report on its way to the tracker, over Overseer's HTTP API. Its files go first and the request for an item
## last, so that an agent never picks up half a report. What was kept is remembered: trying again after a failure
## sends only the rest.

## Another part of the report is in the tracker, and progress() has changed.
signal advanced

const Settings = preload("settings.gd")
const Background = preload("background.gd")
const Request = preload("request.gd")
const SECONDS: float = 120.0

## The report's folder among the tracker's files, and the moment that names its request there.
var _folder: String
var _added: String
## Where the tracker keeps each file, by its name and content.
var _kept: Dictionary[String, String] = {}
## The request was sent once and no answer came, so the tracker may have it.
var _unanswered: bool = false
## Asked right before the request is filed, if it is set: false stops it there, without an error.
var may_file: Callable
var _settings: Settings
var _key: String


func _init() -> void:
	var now: float = Time.get_unix_time_from_system()
	var second: String = Time.get_datetime_string_from_unix_time(int(now))
	_added = "%s.%06d+00:00" % [second, int((now - floorf(now)) * 1000000.0)]
	_folder = "feedback/%sZ-%08x" % [second.replace("-", "").replace(":", ""), randi()]


## What another run of the game needs, to go on as this sender. It does not change.
func identity() -> Dictionary:
	return {"folder": _folder, "added": _added}


## How far it got.
func progress() -> Dictionary:
	return {"tracker": Settings.of_project(Settings.TRACKER), "kept": _kept}


## Goes on as the one that gave these two, in a run of the game that has ended. That may have sent the request, and
## had no time to note it.
func resume(identity_of_it: Dictionary, progress_of_it: Dictionary) -> void:
	_folder = str(identity_of_it.get("folder", _folder))
	_added = str(identity_of_it.get("added", _added))
	_unanswered = true
	# The paths are in the tracker's own folder.
	if progress_of_it.get("tracker") == Settings.of_project(Settings.TRACKER) and progress_of_it.get("kept") is Dictionary:
		_kept.assign(progress_of_it["kept"])


## What would keep any report from being sent and can be known without asking the server, or "".
static func problem(settings: Settings) -> String:
	if settings.key() == "":
		return "The key file named in the settings is missing, or holds no key."
	if Settings.of_project(Settings.TRACKER) == "":
		return "The project names no tracker: set %s in the Project Settings." % Settings.TRACKER
	return ""


## Sends it all: `sections` are as contributor.gd's collect() gives them. Returns what went wrong, or "".
func send(settings: Settings, sections: Array[Dictionary]) -> String:
	_settings = settings
	# Again, as it may have changed since Send was pressed, and each try takes the key anew.
	var wrong: String = problem(settings)
	if wrong != "":
		return wrong
	_key = settings.key()
	var tracker: String = Settings.of_project(Settings.TRACKER)
	# Asked first, so that a wrong key or address is known before megabytes are sent.
	var me: Dictionary = await _ask(HTTPClient.METHOD_GET, "/account/me")
	if me["error"] != "":
		return me["error"]
	var texts: Array[String] = []
	for section: Dictionary in sections:
		var text: String = section["text"]
		for file: Dictionary in section["files"]:
			# Files are megabytes, and the game goes on: what reads all of one is done in a thread.
			var known_by: String = await Background.run(_name_of.bind(file))
			var error: String = await _keep(tracker, file, known_by)
			if error != "":
				return "%s was not sent. %s" % [file["name"], error]
			text = text.replace("{{%s}}" % file["name"], _kept[known_by])
		if text.strip_edges() != "":
			texts.append(text.strip_edges())
	return await _file(tracker, str(me["answer"].get("username", "")), "\n\n".join(texts))


func _file(tracker: String, owner_name: String, text: String) -> String:
	var fields: Dictionary = {
		"added": {"Timestamp": _added}, "owner": {"String": owner_name}, "text": {"String": text},
	}
	var target: Dictionary = {"document": tracker, "address": "project/Inbox"}
	if may_file.is_valid() and not may_file.call():
		return ""
	if _unanswered:
		var there: Dictionary = await _ask(
				HTTPClient.METHOD_GET, "/v1/node", {"document": tracker, "address": "project/Inbox/[%s]" % _added})
		# Anything but a plain no leaves it open whether it is there.
		if there["code"] != 404:
			return there["error"]
	var filed: Dictionary = await _ask(HTTPClient.METHOD_POST, "/v1/append", target, _json({"fields": fields}))
	_unanswered = filed["code"] == 0
	return filed["error"]


func _keep(tracker: String, file: Dictionary, known_by: String) -> String:
	if _kept.has(known_by):
		return ""
	var mime: String = file.get("mime", "")
	var data: PackedByteArray = file["data"]
	if mime == "":
		var path: String = _folder.path_join(file["name"])
		var put: Dictionary = await _ask(HTTPClient.METHOD_PUT, "/v1/file", {"doc": tracker, "path": path}, data)
		if put["error"] == "":
			_kept[known_by] = path
			advanced.emit()
		return put["error"]
	var command: String = "save_overseer_audio" if mime.begins_with("audio/") else "save_overseer_image"
	var body: PackedByteArray = await Background.run(_packed.bind(tracker, mime, data))
	var saved: Dictionary = await _ask(HTTPClient.METHOD_POST, "/api/" + command, {}, body)
	if saved["error"] == "":
		if not saved["answer"].get("result") is String:
			return "The server did not say where it kept it."
		_kept[known_by] = saved["answer"]["result"]
		advanced.emit()
	return saved["error"]


static func _name_of(file: Dictionary) -> String:
	var hashing: HashingContext = HashingContext.new()
	hashing.start(HashingContext.HASH_SHA256)
	if not (file["data"] as PackedByteArray).is_empty():
		hashing.update(file["data"])
	return "%s %s" % [file["name"], hashing.finish().hex_encode()]


static func _packed(tracker: String, mime: String, data: PackedByteArray) -> PackedByteArray:
	var args: Dictionary = {"path": tracker, "mime": mime, "data": Marshalls.raw_to_base64(data)}
	return _json({"document": tracker, "args": args})


static func _json(value: Dictionary) -> PackedByteArray:
	return JSON.stringify(value).to_utf8_buffer()


## One request: {"code": the HTTP status or 0 without an answer, "answer": its JSON, "error": "" or a sentence}.
## The sentences name neither the key nor the address.
func _ask(method: HTTPClient.Method, route: String, query: Dictionary = {},
		body: PackedByteArray = PackedByteArray()) -> Dictionary:
	if not query.is_empty():
		route += "?" + HTTPClient.new().query_string_from_dict(query)
	var headers: PackedStringArray = ["Authorization: Bearer " + _key]
	if method == HTTPClient.METHOD_POST:
		headers.append("Content-Type: application/json")
	var got: Dictionary = await Background.run(Request.run.bind(_settings.server, route, method, headers, body, SECONDS))
	if got["problem"] == Request.NO_ADDRESS:
		return {"code": 0, "answer": {}, "error": "The server's address in the settings is not one."}
	if got["problem"] != "":
		return {"code": 0, "answer": {}, "error": "The server could not be reached: %s." % got["problem"]}
	var code: int = got["code"]
	# It is not followed, as it would take the key along to wherever it points.
	if code in [301, 302, 303, 307, 308]:
		return {"code": code, "answer": {}, "error": "The server sends us on to another address: set that one."}
	var json: JSON = JSON.new()
	var read: bool = json.parse((got["body"] as PackedByteArray).get_string_from_utf8()) == OK and json.data is Dictionary
	var answer: Dictionary = json.data if read else {}
	var error: String = ""
	if code == 401:
		error = "The server does not accept the key."
	elif code < 200 or code >= 300:
		error = ("The server refused it (%d). %s" % [code, answer.get("error", "")]).strip_edges()
	elif not read:
		error = "What answers at that address is not an Overseer server."
	return {"code": code, "answer": answer, "error": error}
