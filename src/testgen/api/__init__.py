"""HTTP API for asynchronous testcase-generation jobs."""


def create_app(*args, **kwargs):
    # Keep importing request models and job primitives free of server side effects.
    from .app import create_app as factory

    return factory(*args, **kwargs)


__all__ = ["create_app"]
