"""The two ways an action block goes wrong: it can't be read, or an action can't be done.
Both go back to the AI as text."""


class ParseError(Exception):
    pass


class ActionError(Exception):
    pass
