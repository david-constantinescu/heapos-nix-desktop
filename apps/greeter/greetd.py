"""Talking to greetd, the program that logs people in: JSON messages, each after a 4-byte length."""
import json
import os
import socket
import struct


class LoginError(Exception):
    """greetd refused: a wrong password, an unknown user, or something wrong on its side."""

    def __init__(self, message, wrong_password=False):
        super().__init__(message)
        self.wrong_password = wrong_password


class Client:
    def __init__(self, path=None, connection=None):
        if connection is None:
            connection = socket.socket(socket.AF_UNIX)
            connection.connect(path or os.environ["GREETD_SOCK"])
        self.connection = connection

    def close(self):
        self.connection.close()

    def _send(self, message):
        data = json.dumps(message).encode()
        self.connection.sendall(struct.pack("=I", len(data)) + data)

    def _read(self, count):
        data = b""
        while len(data) < count:
            piece = self.connection.recv(count - len(data))
            if not piece:
                raise LoginError("The login service closed the connection")
            data += piece
        return data

    def _receive(self):
        (length,) = struct.unpack("=I", self._read(4))
        return json.loads(self._read(length))

    def ask(self, message):
        self._send(message)
        return self._receive()

    def cancel(self):
        try:
            self.ask({"type": "cancel_session"})
        except (LoginError, OSError, ValueError):
            pass

    def log_in(self, username, password, command, environment=()):
        """Sign in. Returns when the session has been started; raises LoginError otherwise.

        greetd may ask several things (a password, then maybe a code): a secret question gets the password,
        a visible one is not expected from a password login and fails, messages are only read."""
        answer = self.ask({"type": "create_session", "username": username})
        try:
            while True:
                kind = answer.get("type")
                if kind == "error":
                    raise LoginError(answer.get("description", "Could not sign in"),
                                     answer.get("error_type") == "auth_error")
                if kind == "success":
                    break
                if kind != "auth_message":
                    raise LoginError("Unexpected answer from the login service")
                if answer.get("auth_message_type") == "secret":
                    answer = self.ask({"type": "post_auth_message_response", "response": password})
                elif answer.get("auth_message_type") in ("info", "error"):
                    answer = self.ask({"type": "post_auth_message_response"})
                else:
                    raise LoginError("This account asks for more than a password, which this screen cannot give")
            answer = self.ask({"type": "start_session", "cmd": list(command), "env": list(environment)})
            if answer.get("type") != "success":
                raise LoginError(answer.get("description", "The session could not be started"))
        except LoginError:
            self.cancel()
            raise
