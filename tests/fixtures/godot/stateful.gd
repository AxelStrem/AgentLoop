extends Node
## A scene that gives its state by itself.

var level: int = 7


func state() -> Dictionary:
	return {"level": level}
