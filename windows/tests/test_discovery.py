"""LAN discovery keeps answering after a network error (on Windows an oversized packet makes recvfrom raise)."""
import socket
import time

from pocketdeck.discovery import is_vpn_address, LanDiscovery


def test_answers_after_a_receive_error():
    host = LanDiscovery("987654321", "PC", tcp_port=17200, udp_port=17431, enable_mdns=False)
    host.start()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b"x" * 4000, ("127.0.0.1", 17431))
            time.sleep(0.3)
            s.settimeout(2)
            s.sendto(b'{"op": "resolve", "id": "987654321"}', ("127.0.0.1", 17431))
            assert b"987654321" in s.recvfrom(2048)[0]
    finally:
        host.stop()


def test_vpn_range() -> None:
    assert [is_vpn_address(ip) for ip in ("100.64.0.1", "100.127.255.254", "100.63.0.1", "100.128.0.1", "192.168.1.6")] == [
        True, True, False, False, False]
