"""Read an explicitly enabled local stream. This process cannot turn on a camera."""
import socket, sys

def pull(path):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(8)
        try:
            s.connect(path)
        except (FileNotFoundError, ConnectionRefusedError):
            raise SystemExit(42)
        while data := s.recv(65536):
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()

if __name__ == '__main__':
    pull('/run/pinesight.sock')
