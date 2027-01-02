extends RefCounted
## One HTTP request, made in a thread by background.gd. The engine's own HTTPRequest will not do: cancelling one that
## has a thread waits for that thread, which waits for the server, so a server that falls silent freezes the game when
## the time is up, and keeps it from ending. Without a thread an upload holds up the frames. Here nothing waits for
## the network but this loop, which looks at the clock and at whether the game ends.

const Background = preload("background.gd")
const NO_ADDRESS: String = "no address"
const PAUSE_MSEC: int = 5
## What one TLS record holds.
const PIECE: int = 16384


## {"code": the HTTP status or 0 without an answer, "body": bytes, "problem": "", NO_ADDRESS or why there is no answer}.
## `server` is as the settings have it, and `route` follows it.
static func run(server: String, route: String, method: HTTPClient.Method, headers: PackedStringArray,
		body: PackedByteArray, seconds: float) -> Dictionary:
	var to: Dictionary = _address(server)
	if to.is_empty():
		return _failed(NO_ADDRESS)
	var until: int = Time.get_ticks_msec() + int(seconds * 1000.0)
	var client: HTTPClient = HTTPClient.new()
	if client.connect_to_host(to["host"], to["port"], TLSOptions.client() if to["tls"] else null) != OK:
		return _failed("nothing answers there")
	while client.get_status() != HTTPClient.STATUS_CONNECTED:
		client.poll()
		match client.get_status():
			HTTPClient.STATUS_CANT_RESOLVE:
				return _failed("its name is not known")
			HTTPClient.STATUS_CANT_CONNECT, HTTPClient.STATUS_DISCONNECTED:
				return _failed("nothing answers there")
			HTTPClient.STATUS_TLS_HANDSHAKE_ERROR:
				return _failed("its certificate was not accepted")
			HTTPClient.STATUS_CONNECTION_ERROR:
				return _failed("the connection broke")
		if _is_over(until):
			return _failed("it took too long")
	# The body is sent here and not by the client, which would wait until all of it has gone.
	if method in [HTTPClient.METHOD_POST, HTTPClient.METHOD_PUT]:
		headers.append("Content-Length: %d" % body.size())
	if client.request(method, to["path"] + route, headers) != OK:
		return _failed("the connection broke")
	# Newer engines send the head only now, and older ones have sent it already. It is small, and goes in one piece.
	client.poll()
	var sent: int = 0
	while sent < body.size():
		var put: Array = client.connection.put_partial_data(body.slice(sent, sent + PIECE))
		if put[0] != OK:
			return _failed("the connection broke")
		sent += put[1]
		if Background.ending or Time.get_ticks_msec() > until or (put[1] == 0 and _is_over(until)):
			return _failed("it took too long")
	while client.get_status() == HTTPClient.STATUS_REQUESTING:
		client.poll()
		if client.get_status() == HTTPClient.STATUS_REQUESTING and _is_over(until):
			return _failed("it took too long")
	if not client.has_response():
		return _failed("the connection broke")
	var code: int = client.get_response_code()
	var answer: PackedByteArray = PackedByteArray()
	while client.get_status() == HTTPClient.STATUS_BODY:
		client.poll()
		if client.get_status() != HTTPClient.STATUS_BODY:
			break
		var piece: PackedByteArray = client.read_response_body_chunk()
		answer.append_array(piece)
		if piece.is_empty() and client.get_status() == HTTPClient.STATUS_BODY and _is_over(until):
			return _failed("it took too long")
	if client.get_status() == HTTPClient.STATUS_CONNECTION_ERROR:
		return _failed("the connection broke")
	client.close()
	return {"code": code, "body": answer, "problem": ""}


static func _failed(problem: String) -> Dictionary:
	return {"code": 0, "body": PackedByteArray(), "problem": problem}


## Waits a little, and returns whether to give up.
static func _is_over(until: int) -> bool:
	OS.delay_msec(PAUSE_MSEC)
	return Background.ending or Time.get_ticks_msec() > until


## {"tls", "host", "port", "path"} of `https://host:port/path`, or {} if it is not one.
static func _address(server: String) -> Dictionary:
	var tls: bool = server.begins_with("https://")
	if not tls and not server.begins_with("http://"):
		return {}
	var rest: String = server.get_slice("://", 1)
	var host: String = rest.get_slice("/", 0)
	var path: String = rest.substr(host.length())
	var port: int = 443 if tls else 80
	# The colons of an IPv6 address are inside brackets.
	var colon: int = host.rfind(":")
	if colon > host.rfind("]"):
		var number: String = host.substr(colon + 1)
		port = number.to_int() if number.is_valid_int() else 0
		host = host.left(colon)
	host = host.trim_prefix("[").trim_suffix("]")
	if host == "" or host.contains("@") or host.contains(" ") or port < 1 or port > 65535:
		return {}
	return {"tls": tls, "host": host, "port": port, "path": path}
