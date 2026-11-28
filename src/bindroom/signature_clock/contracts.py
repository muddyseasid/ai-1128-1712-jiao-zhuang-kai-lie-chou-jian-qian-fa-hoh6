from dataclasses import dataclass
from datetime import datetime, timedelta

from ..bind_lot_cards.contracts import BindingCard, PulltestSlip


@dataclass(frozen=True, slots=True)
class ProofCorrectionWindow:
    binding_inspection_holdout_start: datetime
    binding_inspection_holdout_end: datetime
    proof_correction_frozen_at: datetime
    embargo_hours: int

    def __post_init__(self):
        dates = (self.binding_inspection_holdout_start, self.binding_inspection_holdout_end, self.proof_correction_frozen_at)
        if any(point.utcoffset() is None for point in dates):
            raise ValueError('window_timezone_required')
        if not self.binding_inspection_holdout_start < self.binding_inspection_holdout_end <= self.proof_correction_frozen_at or self.embargo_hours < 0:
            raise ValueError('window_order')

    @property
    def crack_probability_fit_end(self):
        return self.binding_inspection_holdout_start - timedelta(hours=self.embargo_hours)


@dataclass(frozen=True, slots=True)
class BindingCardEvidence:
    binding_card: BindingCard
    pulltest_slip: PulltestSlip

    @property
    def target(self):
        return self.pulltest_slip.value


@dataclass(frozen=True, slots=True)
class BindingCardWindowedPopulation:
    crack_probability_training: tuple[BindingCardEvidence, ...]
    binding_inspection_holdout: tuple[BindingCardEvidence, ...]
    active_binding_cards: tuple[BindingCard, ...]
    excluded: dict[str, int]
    proof_correction_window: ProofCorrectionWindow

    def counts(self):
        return {
            'training': len(self.crack_probability_training), 'holdout': len(self.binding_inspection_holdout),
            'current': len(self.active_binding_cards), 'excluded': dict(sorted(self.excluded.items())),
        }
