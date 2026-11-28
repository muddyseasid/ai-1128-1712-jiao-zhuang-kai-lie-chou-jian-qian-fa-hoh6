"""Stable data objects shared by ingestion, prediction and rehearsal."""
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Scale:
    center: float
    span: float
    lower: float
    upper: float
    nonmissing: int

    def position(self, raw: float) -> float:
        return (raw - self.center) / self.span

    def covers(self, raw: float) -> bool:
        return self.lower <= raw <= self.upper


@dataclass(frozen=True, slots=True)
class BindingCardFeatureVector:
    vector: tuple[float, ...]
    missing: tuple[str, ...]
    crack_probability_out_of_reference: tuple[str, ...]
    crack_probability_known_group: bool
    crack_probability_group_support: int

    def evidence(self):
        return {'missing': list(self.missing), 'extrapolated': list(self.crack_probability_out_of_reference),
                'cohort_known': self.crack_probability_known_group, 'group_support': self.crack_probability_group_support}


@dataclass(frozen=True, slots=True)
class BindingCardFeatureReference:
    binding_card_scales: tuple[Scale, ...]
    support: dict[str, int]
    names: tuple[str, ...]
