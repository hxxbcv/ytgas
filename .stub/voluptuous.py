"""Minimal voluptuous stub for offline tests (never shipped)."""
import re as _re


class _SchemaType:
    def __init__(self, marker, *args, **kwargs):
        self.marker = marker
        self.args = args

    def __repr__(self):
        return f"<{self.marker} {self.args}>"


class Required:
    def __init__(self, key, default=None, msg=None):
        self.key = key
        self.default = default

    def __hash__(self):
        return hash(("Required", self.key))

    def __eq__(self, other):
        return isinstance(other, Required) and other.key == self.key


class Optional(Required):
    def __hash__(self):
        return hash(("Optional", self.key))

    def __eq__(self, other):
        return isinstance(other, Optional) and other.key == self.key


class Range:
    def __init__(self, min=None, max=None, min_included=True, max_included=True, msg=None):
        self.min = min
        self.max = max


class Coerce:
    def __init__(self, type_):
        self.type = type_


class All:
    def __init__(self, *validators):
        self.validators = validators


class Length:
    def __init__(self, min=None, max=None, msg=None):
        self.min = min
        self.max = max


class Match:
    def __init__(self, pattern, msg=None):
        self.pattern = pattern


class In:
    def __init__(self, container, *args, **kwargs):
        self.container = container


def Schema(schema, required=False, extra=None):
    return _SchemaType("Schema", schema, required=required, extra=extra)
