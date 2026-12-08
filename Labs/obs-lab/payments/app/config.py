from dataclasses import dataclass, replace
from typing import Literal

LabelMode = Literal["route", "raw"]

DELAY_RANGE = (0, 5000)
LABEL_MODES = ("route", "raw")


@dataclass(frozen=True)
class RuntimeConfig:
    bank_delay_ms: int = 20
    bank_error_rate: float = 0.0
    label_mode: LabelMode = "route"


def _validate(config: RuntimeConfig) -> None:
    if not DELAY_RANGE[0] <= config.bank_delay_ms <= DELAY_RANGE[1]:
        msg = f"bank_delay_ms must be in {DELAY_RANGE[0]}..{DELAY_RANGE[1]}"
        raise ValueError(msg)
    if not 0.0 <= config.bank_error_rate <= 1.0:
        msg = "bank_error_rate must be in [0, 1]"
        raise ValueError(msg)
    if config.label_mode not in LABEL_MODES:
        msg = f"label_mode must be one of {LABEL_MODES}"
        raise ValueError(msg)


class ConfigStore:
    """Настройки стенда в памяти процесса; менять их можно на лету через /admin/config."""

    def __init__(self) -> None:
        self._config = RuntimeConfig()

    def get(self) -> RuntimeConfig:
        return self._config

    def update(self, **changes: object) -> RuntimeConfig:
        candidate = replace(self._config, **changes)
        _validate(candidate)
        self._config = candidate
        return candidate

    def reset(self) -> RuntimeConfig:
        self._config = RuntimeConfig()
        return self._config
