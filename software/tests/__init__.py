def __getattr__(name):
    if name == "load_context":
        from scheduling.queue import load_context
        return load_context

    raise AttributeError(
        f"module {__name__!r} has no attribute {name!r}"
    )