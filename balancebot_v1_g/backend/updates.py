import threading

_condition = threading.Condition()
_version = 0


def current_version() -> int:
    with _condition:
        return _version


def publish() -> None:
    global _version
    with _condition:
        _version += 1
        _condition.notify_all()


def wait_for_change(version: int, timeout: float = 25) -> int:
    with _condition:
        if _version == version:
            _condition.wait(timeout)
        return _version
