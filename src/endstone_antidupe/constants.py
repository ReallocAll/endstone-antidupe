from __future__ import annotations

RESTRICTED_BLOCK_CONTAINERS: frozenset[str] = frozenset({
    "minecraft:hopper",
    "minecraft:dropper",
    "minecraft:dispenser",
    "minecraft:furnace",
    "minecraft:blast_furnace",
    "minecraft:smoker",
    "minecraft:brewing_stand",
    "minecraft:crafter",
})

DEFAULT_REBUILD_CONTAINER_TYPES: tuple[str, ...] = ("minecraft:hopper",)

RESTRICTED_ENTITY_CONTAINERS: frozenset[str] = frozenset({
    "minecraft:hopper_minecart",
})

def is_bundle_type(type_id: str) -> bool:
    value = (type_id or "").strip().lower()
    return value == "minecraft:bundle" or (
        value.startswith("minecraft:") and value.endswith("_bundle")
    )
