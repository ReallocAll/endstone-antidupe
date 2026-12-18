from endstone_antidupe.protocol import GuardWire, container_open_id
from .helpers import PACKET_INVENTORY_CONTENT, PACKET_INVENTORY_SLOT, auth_input_payload


def test_player_auth_input_stack_request_flag():
    wire = GuardWire(2193)
    assert wire.transfer_auth_input_allowed(auth_input_payload(stack_request=False))
    assert not wire.transfer_auth_input_allowed(auth_input_payload(stack_request=True))


def test_container_ids():
    wire = GuardWire(2193)
    assert container_open_id(bytes([5])) == 5
    assert container_open_id(bytes([255])) == -1
    assert wire.inventory_sync_container_id(PACKET_INVENTORY_CONTENT, bytes([5])) == 5
    assert wire.inventory_sync_container_id(PACKET_INVENTORY_SLOT, bytes([5])) == 5


def test_codec_selection_and_normal_input():
    import bedrock_protocol as bp

    versions = [int(name[1:]) for name in vars(bp) if name.startswith("v") and name[1:].isdigit()]
    for protocol in (924, 1001, 2168, 2193, 2225, 2259):
        if protocol < min(versions):
            continue
        wire = GuardWire(protocol)
        packet = wire.packets["PlayerAuthInputPacket"]()
        assert wire.transfer_auth_input_allowed(wire.codec.encode(packet))
    assert GuardWire(max(versions) + 1).codec.VERSION == max(versions)
