extends Node
## One report on its way to the tracker, over Overseer's HTTP API. Its files go first and the request for an item
## last, so that an agent never picks up half a report. What was kept is remembered: trying again after a failure
## sends only the rest.

const Settings = preload("settings.gd")
const SECONDS: float = 120.0

## The report's folder among the tracker's files, and the moment that names its request there.
var _folder: String
var _added: String
## Where the tracker keeps each file, by its name and content.
var _kept: Dictionary[String, String] = {}
## The request was sent once and no answer came, so the tracker may have it.
var _unanswered: bool = false
var _settings: Settings
var _key: String


func _init() -> void:
	var now: float = Time.get_unix_time_from_system()
	var second: String = Time.get_datetime_string_from_unix_time(int(now))
	_added = "%s.%06d+00:00" % [second, int((now - floorf(now)) * 1000000.0)]
	_folder = "feedback/%sZ-%08x" % [second.replace("-", "").replace(":", ""), randi()]


## Sends it all: `sections` are as contributor.gd's collect() gives them. Returns what went wrong, or "".
func send(settings: Settings, sections: Array[Dictionary]) -> String:
	_settings = settings
	_key = settings.key()
	if _key == "":
		return "The key file named in the settings is missing, or holds no key."
	var tracker: String = Settings.of_project(Settings.TRACKER)
	if tracker == "":
		return "The project names no tracker: set %s in the Project Settings." % Settings.TRACKER
	# Asked first, so that a wrong key or address is known before megabytes are sent.
	var me: Dictionary = await _ask(HTTPClient.METHOD_GET, "/account/me")
	if me["error"] != "":
		return me["error"]
	var texts: Array[String] = []
	for section: Dictionary in sections:
		var text: String = section["text"]
		for file: Dictionary in section["files"]:
			var error: String = await _keep(tracker, file)
			if error != "":
				return "%s was not sent. %s" % [file["name"], error]
			text = text.replace("{{%s}}" % file["name"], _kept[_name_of(file)])
		if text.strip_edges() != "":
			texts.append(text.strip_edges())
	return await _file(tracker, str(me["answer"].get("username", "")), "\n\n".join(texts))


func _file(tracker: String, owner_name: String, text: String) -> String:
	var fields: Dictionary = {
		"added": {"Timestamp": _added}, "owner": {"String": owner_name}, "text": {"String": text},
	}
	var target: Dictionary = {"document": tracker, "address": "project/Inbox"}
	if _unanswered:
		var there: Dictionary = await _ask(
				HTTPClient.METHOD_GET, "/v1/node", {"document": tracker, "address": "project/Inbox/[%s]" % _added})
		if there["error"] == "":
			return ""
	var filed: Dictionary = await _ask(HTTPClient.METHOD_POST, "/v1/append", target, _json({"fields": fields}))
	_unanswered = filed["code"] == 0
	return filed["error"]


func _keep(tracker: String, file: Dictionary) -> String:
	if _kept.has(_name_of(file)):
		return ""
	var mime: String = file.get("mime", "")
	var data: PackedByteArray = file["data"]
	if mime == "":
		var path: String = _folder.path_join(file["name"])
		var put: Dictionary = await _ask(HTTPClient.METHOD_PUT, "/v1/file", {"doc": tracker, "path": path}, data)
		if put["error"] == "":
			_kept[_name_of(file)] = path
		return put["error"]
	var command: String = "save_overseer_audio" if mime.begins_with("audio/") else "save_overseer_image"
	var args: Dictionary = {"path": tracker, "mime": mime, "data": Marshalls.raw_to_base64(data)}
	var saved: Dictionary = await _ask(
			HTTPClient.METHOD_POST, "/api/" + command, {}, _json({"document": tracker, "args": args}))
	if saved["error"] == "":
		if not saved["answer"].get("result") is String:
			return "The server did not say where it kept it."
		_kept[_name_of(file)] = saved["answer"]["result"]
	return saved["error"]


static func _name_of(file: Dictionary) -> String:
	var hashing: HashingContext = HashingContext.new()
	hashing.start(HashingContext.HASH_SHA256)
	if not (file["data"] as PackedByteArray).is_empty():
		hashing.update(file["data"])
	return "%s %s" % [file["name"], hashing.finish().hex_encode()]


static func _json(value: Dictionary) -> PackedByteArray:
	return JSON.stringify(value).to_utf8_buffer()


## One request: {"code": the HTTP status or 0 without an answer, "answer": its JSON, "error": "" or a sentence}.
## The sentences name neither the key nor the address.
func _ask(method: HTTPClient.Method, route: String, query: Dictionary = {},
		body: PackedByteArray = PackedByteArray()) -> Dictionary:
	var http: HTTPRequest = HTTPRequest.new()
	http.timeout = SECONDS
	http.use_threads = true
	# A redirect would take the key along to wherever it points.
	http.max_redirects = 0
	add_child(http)
	var url: String = _settings.server + route
	if not query.is_empty():
		url += "?" + HTTPClient.new().query_string_from_dict(query)
	var headers: PackedStringArray = ["Authorization: Bearer " + _key]
	if method == HTTPClient.METHOD_POST:
		headers.append("Content-Type: application/json")
	if http.request_raw(url, headers, method, body) != OK:
		http.queue_free()
		return {"code": 0, "answer": {}, "error": "The server's address in the settings is not one."}
	var got: Array = await http.request_completed
	http.queue_free()
	if got[0] == HTTPRequest.RESULT_REDIRECT_LIMIT_REACHED:
		return {"code": got[1], "answer": {}, "error": "The server sends us on to another address: set that one."}
	if got[0] != HTTPRequest.RESULT_SUCCESS:
		var why: String = {
			HTTPRequest.RESULT_CANT_RESOLVE: "its name is not known",
			HTTPRequest.RESULT_CANT_CONNECT: "nothing answers there",
			HTTPRequest.RESULT_TLS_HANDSHAKE_ERROR: "its certificate was not accepted",
			HTTPRequest.RESULT_TIMEOUT: "it took too long",
		}.get(got[0], "the connection broke")
		return {"code": 0, "answer": {}, "error": "The server could not be reached: %s." % why}
	var json: JSON = JSON.new()
	var read: bool = json.parse((got[3] as PackedByteArray).get_string_from_utf8()) == OK and json.data is Dictionary
	var answer: Dictionary = json.data if read else {}
	var error: String = ""
	if got[1] == 401:
		error = "The server does not accept the key."
	elif got[1] < 200 or got[1] >= 300:
		error = ("The server refused it (%d). %s" % [got[1], answer.get("error", "")]).strip_edges()
	elif not read:
		error = "What answers at that address is not an Overseer server."
	return {"code": got[1], "answer": answer, "error": error}
