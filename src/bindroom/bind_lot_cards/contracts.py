from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class BindingCard:
    key: str
    press_revision: int
    print_cell: str
    binding_class: str
    logged_at: datetime
    proof_received: datetime
    press_closes: datetime
    values: tuple[float | None, ...]
    destructive_copies: int
    print_priority: int
    proof_sealed: bool
    binder_signed: bool
    press_session: str

    @property
    def binding_card_identity(self) -> tuple[str, int]:
        return self.key, self.press_revision


@dataclass(frozen=True, slots=True)
class PulltestSlip:
    key: str
    press_revision: int
    pulltest_slip_confirmed_at: datetime
    proof_received: datetime
    value: float


@dataclass(frozen=True, slots=True)
class BindingCardRejection:
    line: int
    key: str
    reason: str


@dataclass(frozen=True, slots=True)
class BindingCardIntake:
    records: tuple[BindingCard, ...]
    binding_card_rejections: tuple[BindingCardRejection, ...]
    binding_card_retries: int = 0
