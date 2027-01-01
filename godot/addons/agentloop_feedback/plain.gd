extends RefCounted
## Makes any value of the game's into what JSON can hold, cut short. Objects are named and never followed, so nothing
## goes round in circles through them.

const DEEPEST: int = 4
const MOST_ITEMS: int = 50
const LONGEST: int = 500

## How many more values it may write: lists in lists would grow without end.
var budget: int
## Of each list and dictionary.
var most_items: int


func _init(most_values: int = 5000, items: int = MOST_ITEMS) -> void:
	budget = most_values
	most_items = items


func of(value: Variant, depth: int = 0) -> Variant:
	budget -= 1
	if budget < 0:
		return "... cut"
	match typeof(value):
		TYPE_NIL, TYPE_BOOL, TYPE_INT:
			return value
		TYPE_FLOAT:
			return value if is_finite(value) else str(value)
		TYPE_STRING, TYPE_STRING_NAME, TYPE_NODE_PATH:
			var text: String = str(value)
			return text if text.length() <= LONGEST else "%s... cut, of %d characters" % [text.left(LONGEST), text.length()]
		TYPE_OBJECT:
			return named(value)
		TYPE_DICTIONARY:
			return _of_dictionary(value, depth)
	if typeof(value) >= TYPE_ARRAY and typeof(value) < TYPE_MAX:
		return _of_list(value, depth)
	return str(value)


func _of_dictionary(value: Dictionary, depth: int) -> Variant:
	if depth >= DEEPEST and not value.is_empty():
		return "{... %d entries}" % value.size()
	var made: Dictionary = {}
	for key: Variant in value:
		if made.size() >= most_items:
			made["..."] = "cut, of %d entries" % value.size()
			break
		made[named(key) if key is Object else str(key).left(LONGEST)] = of(value[key], depth + 1)
	return made


## An array, packed or not.
func _of_list(value: Variant, depth: int) -> Variant:
	var count: int = value.size()
	if depth >= DEEPEST and count > 0:
		return "[... %d items]" % count
	var made: Array = []
	for i: int in mini(count, most_items):
		made.append(of(value[i], depth + 1))
	if count > most_items:
		made.append("... cut, of %d items" % count)
	return made


## An object by its class and where it is found.
static func named(value: Variant) -> Variant:
	if not is_instance_valid(value):
		return null if value == null else "<freed>"
	var node: Node = value as Node
	if node != null:
		return "<%s %s>" % [node.get_class(), str(node.get_path()) if node.is_inside_tree() else "outside the tree"]
	var resource: Resource = value as Resource
	if resource != null and resource.resource_path != "":
		return "<%s %s>" % [resource.get_class(), resource.resource_path]
	return "<%s>" % (value as Object).get_class()


## The variables of an object's script, by name.
func variables(object: Object) -> Dictionary:
	var made: Dictionary = {}
	for property: Dictionary in object.get_property_list():
		if property["usage"] & PROPERTY_USAGE_SCRIPT_VARIABLE:
			made[property["name"]] = of(object.get(property["name"]))
	return made
