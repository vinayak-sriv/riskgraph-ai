import socket

from tools.dev.verify_release import available_local_port


def test_available_local_port_can_be_bound():
    port = available_local_port()

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", port))
