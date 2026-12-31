extends RefCounted
## Work off the main thread, awaited on it: `await Background.run(callable)`.


static func run(work: Callable) -> Variant:
	var thread: Thread = Thread.new()
	if thread.start(work) != OK:
		return work.call()
	while thread.is_alive():
		await (Engine.get_main_loop() as SceneTree).process_frame
	return thread.wait_to_finish()
