from __future__ import annotations

from types import ModuleType

import bedrock_protocol as bp


# These input semantics are known to be safe for an in-progress transfer.
# Newly added or unrecognized actions are not assumed to be harmless.
_SAFE_INPUT_NAMES = frozenset("""
    ASCEND DESCEND NORTH_JUMP_DEPRECATED JUMP_DOWN SPRINT_DOWN CHANGE_HEIGHT
    JUMPING AUTO_JUMPING_IN_WATER SNEAKING SNEAK_DOWN UP DOWN LEFT RIGHT
    UP_LEFT UP_RIGHT WANT_UP WANT_DOWN WANT_DOWN_SLOW WANT_UP_SLOW SPRINTING
    ASCEND_BLOCK DESCEND_BLOCK SNEAK_TOGGLE_DOWN PERSIST_SNEAK START_SPRINTING
    STOP_SPRINTING START_SNEAKING STOP_SNEAKING START_SWIMMING STOP_SWIMMING
    START_JUMPING START_GLIDING STOP_GLIDING HANDLED_TELEPORT EMOTING MISSED_SWING
    START_CRAWLING STOP_CRAWLING START_FLYING STOP_FLYING CLIENT_ACK_SERVER_DATA
    IS_IN_CLIENT_PREDICTED_VEHICLE PADDLING_LEFT PADDLING_RIGHT
    BLOCK_BREAKING_DELAY_ENABLED HORIZONTAL_COLLISION VERTICAL_COLLISION
    DOWN_LEFT DOWN_RIGHT IS_CAMERA_RELATIVE_MOVEMENT_ENABLED_DEPRECATED
    IS_ROT_CONTROLLED_BY_MOVE_DIRECTION_DEPRECATED STOP_SPIN_ATTACK
    IS_HOTBAR_ONLY_TOUCH JUMP_RELEASED_RAW JUMP_PRESSED_RAW JUMP_CURRENT_RAW
    SNEAK_RELEASED_RAW SNEAK_PRESSED_RAW SNEAK_CURRENT_RAW INTERNAL_UPDATE
""".split())
_VARUINT32_MAX_BYTES = 5


def select_codec(protocol: int) -> ModuleType:
    revisions = {
        int(name[1:]): codec
        for name, codec in vars(bp).items()
        if name.startswith("v") and name[1:].isdigit() and isinstance(codec, ModuleType)
    }
    selected = max((number for number in revisions if number <= protocol), default=None)
    if selected is None:
        raise ImportError("No Bedrock packet codec at or below the server protocol")
    return revisions[selected]


class GuardWire:
    """Select packet types and inspect complete control frames with the server codec."""

    def __init__(self, protocol: int) -> None:
        self.codec = select_codec(protocol)
        self.packets = {packet.__name__: packet for packet in self.codec.packets.values()}
        self.inventory_transaction = self.packets["InventoryTransactionPacket"].ID
        self.container_open = self.packets["ContainerOpenPacket"].ID
        self.container_close = self.packets["ContainerClosePacket"].ID
        self.inventory_content = self.packets["InventoryContentPacket"].ID
        self.inventory_slot = self.packets["InventorySlotPacket"].ID
        self.auth_input = self.packets["PlayerAuthInputPacket"].ID
        self.item_stack_request = self.packets["ItemStackRequestPacket"].ID
        self.change_dimension = self.packets["ChangeDimensionPacket"].ID
        self.player_action = self.packets["PlayerActionPacket"].ID
        self.loading_screen = self.packets["ServerboundLoadingScreenPacket"].ID
        self.direct_transactions = frozenset((self.inventory_transaction, self.item_stack_request))
        self.send_relevant = frozenset((
            self.container_open, self.container_close, self.inventory_content, self.inventory_slot,
        ))
        self.receive_relevant = self.direct_transactions | {self.container_close, self.auth_input}
        self.liveness = frozenset(self.packets[name].ID for name in (
            "DisconnectPacket", "RespawnPacket", "NetworkStackLatencyPacket",
        ))
        self.terrain = frozenset(self.packets[name].ID for name in (
            "RequestChunkRadiusPacket", "ClientCacheBlobStatusPacket", "SubChunkRequestPacket",
        ))
        auth_type = self.packets["PlayerAuthInputPacket"]
        self.safe_flags = frozenset(flag for flag in auth_type.InputData if flag.name in _SAFE_INPUT_NAMES)
        self.safe_mask = sum(1 << int(flag) for flag in self.safe_flags)

    def _decode(self, packet_id: int, payload: bytes):
        try:
            packet = self.codec.decode(self.codec.packets[packet_id], payload)
            return packet if self.codec.encode(packet) == payload else None
        except (bp.DecodeError, bp.EncodeError, TypeError, ValueError, OverflowError):
            return None

    def change_dimension_target(self, payload: bytes) -> int | None:
        packet = self._decode(self.change_dimension, payload)
        return int(packet.dimension_id) if packet is not None else None

    def transfer_terrain_packet_allowed(self, packet_id: int, payload: bytes) -> bool:
        return packet_id in self.terrain and self._decode(packet_id, payload) is not None

    def transfer_loading_screen_allowed(self, payload: bytes) -> bool:
        packet = self._decode(self.loading_screen, payload)
        return packet is not None and getattr(
            packet.serverbound_loading_screen_packet_type, "name", ""
        ) in ("START_LOADING_SCREEN", "END_LOADING_SCREEN")

    def transfer_player_action_allowed(self, payload: bytes) -> bool:
        packet = self._decode(self.player_action, payload)
        return packet is not None and getattr(packet.action, "name", "") in (
            "RESPAWN", "CHANGE_DIMENSION_ACK", "HANDLED_TELEPORT", "SWAP_OFFHAND",
        )

    def transfer_auth_input_allowed(self, payload: bytes) -> bool:
        packet = self._decode(self.auth_input, payload)
        if packet is None:
            return False
        flags = packet.input_data
        if isinstance(flags, int):
            # Older layouts serialize optional actions only when flagged.
            return flags & ~self.safe_mask == 0
        return (
            all(flag in self.safe_flags for flag in flags)
            and packet.item_use_transaction is None
            and packet.item_stack_request is None
            and packet.player_block_actions is None
        )

    def inventory_sync_container_id(self, packet_id: int, payload: bytes) -> int | None:
        # Only correlate the leading window ID of server-originated inventory
        # frames. Do not require the heuristic item marker to decode as a known
        # item stack, and never use this prefix as destructive-action evidence.
        if not payload:
            return None
        if packet_id == self.inventory_content:
            parsed = _read_varuint(payload, 0, _VARUINT32_MAX_BYTES)
            return parsed[0] if parsed is not None else None
        if packet_id == self.inventory_slot:
            return _read_int8(payload[0])
        return None


def _read_varuint(data: bytes, offset: int, max_bytes: int) -> tuple[int, int] | None:
    value = 0
    shift = 0
    end = min(len(data), offset + max_bytes)
    for index in range(offset, end):
        byte = data[index]
        value |= (byte & 0x7F) << shift
        if (byte & 0x80) == 0:
            return value, index + 1
        shift += 7
        if shift >= max_bytes * 7:
            return None
    return None


def _read_int8(value: int) -> int:
    return value - 256 if value >= 128 else value


def container_open_id(payload: bytes) -> int | None:
    """Read the leading server-originated container window ID.

    ContainerID is serialized as int8 in ContainerOpen and ContainerClose.
    """
    if not payload:
        return None
    return _read_int8(payload[0])


