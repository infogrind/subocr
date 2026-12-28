"""The single exception type for user-facing failures."""


class SubocrError(Exception):
    """A condition the user can fix (bad input, missing tool) -- not a bug.

    The CLI prints these as `Error: ...`; everything else is a real traceback.
    """
