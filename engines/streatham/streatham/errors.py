"""Exception types. Each one means a gate closed, not that the harness crashed."""


class StreathamError(Exception):
    """Base class for every refusal this harness makes."""


class ConfigError(StreathamError):
    pass


class ScopeError(StreathamError):
    """The requested asset or action is outside the signed scope."""


class RoleError(StreathamError):
    """A role is unknown, malformed, or submitting outside its mandate."""


class ValidationError(StreathamError):
    """A structured record is malformed. Malformed records are never stored."""


class StoreError(StreathamError):
    pass


class TransitionError(StoreError):
    """An illegal state transition or a transition without its gate record."""


class BudgetExhausted(StreathamError):
    pass


class AdjustmentRequired(StreathamError):
    """A learning signal exists and no adjustment was logged before the next pass."""

    def __init__(self, message, signals=None):
        super().__init__(message)
        self.signals = signals or []


class SandboxError(StreathamError):
    pass


class TriagerError(StreathamError):
    pass
