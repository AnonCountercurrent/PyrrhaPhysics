"""Incremental token ownership for Maya exports."""
import json
from pathlib import Path
from uuid import uuid4


class Sampling:
    def __init__(self, command, args):
        self._command = command
        self.args = args
        self.token = uuid4().hex
        self.active = False
        self.completed = 0
        self.info = None

    def begin(self):
        if self.info is not None:
            raise RuntimeError("Create a new export for each capture.")
        data = self._command(begin=self.token, **self.args)
        self.active = True
        try:
            self.info = json.loads(data)
        except Exception:
            self.cancel()
            raise
        return self.info

    def step(self):
        if not self.active:
            raise RuntimeError("No active capture.")
        try:
            self.completed = self._command(sample=self.token)
            return self.completed
        except Exception:
            self.cancel()
            raise

    def finish(self):
        if not self.active:
            raise RuntimeError("No active capture.")
        try:
            path = self._command(finish=self.token)
            self.active = False
            return Path(path)
        except Exception:
            self.cancel()
            raise

    def cancel(self):
        if self.active:
            self.active = False
            self._command(abort=self.token)
