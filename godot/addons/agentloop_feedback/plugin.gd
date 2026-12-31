@tool
extends EditorPlugin
## Puts the overlay into the game as an autoload, and its settings into the Project Settings. Offers to let the game
## use the microphone, which Godot allows only where the project says so.

const Settings = preload("settings.gd")
const Recorder = preload("recorder.gd")
const AUTOLOAD: String = "AgentLoopFeedback"
## Of the editor's program alone, so that an exported game does not open the microphone.
const INPUT_SETTING: String = Recorder.INPUT_SETTING + ".editor"
const MENU: String = "AgentLoop Feedback: Turn On Voice Messages..."

var _offer: ConfirmationDialog


func _enable_plugin() -> void:
	add_autoload_singleton(AUTOLOAD, (get_script() as Script).resource_path.get_base_dir() + "/feedback.gd")
	if not Recorder.allowed():
		_offer_microphone()


func _disable_plugin() -> void:
	remove_autoload_singleton(AUTOLOAD)


func _enter_tree() -> void:
	Settings.declare()
	add_tool_menu_item(MENU, _offer_microphone)


func _exit_tree() -> void:
	remove_tool_menu_item(MENU)
	if _offer != null:
		_offer.queue_free()
		_offer = null


func _offer_microphone() -> void:
	if _offer == null:
		_offer = ConfirmationDialog.new()
		_offer.name = "AgentLoopVoiceOffer"
		_offer.title = "Voice messages"
		_offer.dialog_text = "Let the game use the microphone, for voice messages in the feedback overlay?\n\n" \
				+ "This sets audio/driver/enable_input.editor in the project, for everyone who works on it. Exported\n" \
				+ "games are left as they are. A Mac may ask for the microphone as the game starts."
		_offer.ok_button_text = "Turn it on"
		_offer.cancel_button_text = "Not now"
		_offer.confirmed.connect(_allow_microphone)
	if not _offer.visible:
		EditorInterface.popup_dialog_centered(_offer)


func _allow_microphone() -> void:
	ProjectSettings.set_setting(INPUT_SETTING, true)
	ProjectSettings.save()
