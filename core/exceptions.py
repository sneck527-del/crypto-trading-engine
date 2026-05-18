class EngineError(Exception):
    pass


class RiskViolationError(EngineError):
    pass


class EvolutionError(EngineError):
    pass


class SecretNotFoundError(EngineError):
    pass


class InsufficientDataError(EngineError):
    pass


class StrategyError(EngineError):
    pass


class OrderExecutionError(EngineError):
    pass
