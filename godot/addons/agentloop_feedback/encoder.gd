extends RefCounted
## Makes one recording small enough to keep in the tracker's folder, which git remembers for good. Godot gives scripts
## no encoder, so ffmpeg makes it Opus in WebM, as Overseer's page records. Without ffmpeg it becomes a mono WAV of
## 16 kHz, about eight times larger, in which speech is still clear.

const RATE: int = 16000
const FOLDER: String = "user://agentloop_feedback"
const OPUS: PackedStringArray = ["-ac", "1", "-c:a", "libopus", "-b:a", "32k", "-application", "voip"]
## Eight minutes take ffmpeg a few seconds.
const PATIENCE_MSEC: int = 60000
## What a WebM file begins with.
const EBML: PackedByteArray = [0x1A, 0x45, 0xDF, 0xA3]

var _stopped: bool = false
var _thread: Thread
var _pid: int = 0
var _files: Array[String] = []


## The program to use, or "": the one the developer named, else one on the PATH, else where Homebrew puts it, as a
## program opened from the macOS Finder does not get the shell's PATH.
static func find(named: String) -> String:
	if named != "":
		return named if FileAccess.file_exists(named) else ""
	var windows: bool = OS.get_name() == "Windows"
	var folders: PackedStringArray = OS.get_environment("PATH").split(";" if windows else ":", false)
	if not windows:
		folders.append_array(["/opt/homebrew/bin", "/usr/local/bin"])
	for folder: String in folders:
		var program: String = folder.path_join("ffmpeg.exe" if windows else "ffmpeg")
		if folder.is_absolute_path() and FileAccess.file_exists(program):
			return program
	return ""


## {"name", "mime", "data"} as contributor.gd's files are, or {} once stopped. `program` is ffmpeg, or "" for none.
func encode(sound: AudioStreamWAV, program: String) -> Dictionary:
	if program != "":
		var webm: PackedByteArray = await _compressed(sound, program)
		if not webm.is_empty():
			return {"name": "voice.webm", "mime": "audio/webm", "data": webm}
	if _stopped:
		return {}
	var wav: Variant = await _worked(_small_wav.bind(sound.data, sound.mix_rate))
	return {} if _stopped or wav == null else {"name": "voice.wav", "mime": "audio/wav", "data": wav}


## Gives up, and leaves nothing behind: no thread, no process and no file.
func stop() -> void:
	_stopped = true
	if _thread != null and _thread.is_started():
		_thread.wait_to_finish()
	if _pid > 0:
		OS.kill(_pid)
		_pid = 0
	_clean()


## Empty if ffmpeg did not manage.
func _compressed(sound: AudioStreamWAV, program: String) -> PackedByteArray:
	DirAccess.make_dir_recursive_absolute(FOLDER)
	_forget_old()
	var base: String = "%s/%d-%d" % [FOLDER, OS.get_process_id(), Time.get_ticks_usec()]
	_files = [base + ".wav", base + ".webm"]
	var saved: Variant = await _worked(sound.save_to_wav.bind(_files[0]))
	if _stopped:
		return PackedByteArray()
	var data: PackedByteArray = PackedByteArray()
	if saved == OK:
		var args: PackedStringArray = ["-nostdin", "-loglevel", "quiet", "-y", "-i", ProjectSettings.globalize_path(_files[0])]
		_pid = OS.create_process(program, args + OPUS + PackedStringArray([ProjectSettings.globalize_path(_files[1])]))
		var until: int = Time.get_ticks_msec() + PATIENCE_MSEC
		while _pid > 0 and OS.is_process_running(_pid):
			if Time.get_ticks_msec() > until:
				OS.kill(_pid)
				_pid = 0
				break
			await (Engine.get_main_loop() as SceneTree).process_frame
		if _pid > 0 and OS.get_process_exit_code(_pid) == 0 and FileAccess.file_exists(_files[1]):
			data = FileAccess.get_file_as_bytes(_files[1])
		_pid = 0
	_clean()
	return data if data.slice(0, 4) == EBML else PackedByteArray()


func _clean() -> void:
	for file: String in _files:
		if FileAccess.file_exists(file):
			DirAccess.remove_absolute(file)
	_files.clear()


## A game that crashed left its files. Another that runs now has newer ones.
func _forget_old() -> void:
	for file: String in DirAccess.get_files_at(FOLDER):
		var path: String = FOLDER.path_join(file)
		if Time.get_unix_time_from_system() - FileAccess.get_modified_time(path) > 3600.0:
			DirAccess.remove_absolute(path)


## Like background.gd, but stop() can wait for it. Null if stopped.
func _worked(work: Callable) -> Variant:
	var thread: Thread = Thread.new()
	_thread = thread
	thread.start(work)
	while thread.is_alive():
		await (Engine.get_main_loop() as SceneTree).process_frame
	return thread.wait_to_finish() if thread.is_started() else null


## A whole WAV file from 16-bit stereo: both channels as one, at 16 kHz or the rate it has if that is lower. Each new
## sample is an average of those around it, the nearer the heavier, which is the low-pass.
func _small_wav(data: PackedByteArray, rate: int) -> PackedByteArray:
	var new_rate: int = mini(RATE, rate)
	var reach: float = float(rate) / new_rate
	@warning_ignore("integer_division")
	var frames: int = data.size() / 4
	var count: int = int(frames / reach)
	var samples: PackedByteArray = PackedByteArray()
	samples.resize(count * 2)
	for i: int in count:
		if i % RATE == 0 and _stopped:
			break
		var middle: float = i * reach
		var sum: float = 0.0
		var weights: float = 0.0
		for at: int in range(maxi(ceili(middle - reach), 0), mini(floori(middle + reach), frames - 1) + 1):
			var weight: float = 1.0 - absf(at - middle) / reach
			sum += weight * (data.decode_s16(at * 4) + data.decode_s16(at * 4 + 2))
			weights += weight
		samples.encode_s16(i * 2, roundi(sum / weights / 2.0))
	var file: StreamPeerBuffer = StreamPeerBuffer.new()
	file.put_data("RIFF".to_ascii_buffer())
	file.put_u32(36 + samples.size())
	file.put_data("WAVEfmt ".to_ascii_buffer())
	file.put_u32(16)
	file.put_u16(1) # PCM
	file.put_u16(1) # one channel
	file.put_u32(new_rate)
	file.put_u32(new_rate * 2)
	file.put_u16(2)
	file.put_u16(16)
	file.put_data("data".to_ascii_buffer())
	file.put_u32(samples.size())
	file.put_data(samples)
	return file.data_array
