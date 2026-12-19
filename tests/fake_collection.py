"""Progress recorder for tests that use the real collection backend."""


class FakeProgress:
    def __init__(self) -> None:
        self.calls = []

    def start(self, **kwargs) -> None:
        self.calls.append(("start", kwargs))

    def finish(self) -> None:
        self.calls.append(("finish", {}))
