extends RefCounted
## Work off the main thread, awaited on it: `await Background.run(callable)`.

## The game ends: work that waits for something outside it gives up.
static var ending: bool = false

static var _threads: Array[Thread] = []


static func run(work: Callable) -> Variant:
	var thread: Thread = Thread.new()
	if thread.start(work) != OK:
		return work.call()
	_threads.append(thread)
	while thread.is_alive():
		await (Engine.get_main_loop() as SceneTree).process_frame
	_threads.erase(thread)
	return thread.wait_to_finish() if thread.is_started() else null


## Before the game ends: a thread must be waited for, and whoever awaits it will not wake again.
static func finish() -> void:
	ending = true
	for thread: Thread in _threads:
		if thread.is_started():
			thread.wait_to_finish()
	_threads.clear()
