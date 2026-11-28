from dataclasses import dataclass

from ..spine_features.contracts import BindingCardFeatureVector, BindingCardFeatureReference


@dataclass(frozen=True, slots=True)
class CrackProbability:
    key: str
    value: float
    crack_probability_baseline: float
    feature_evidence: BindingCardFeatureVector
    effects: tuple[tuple[str, float], ...]

    def display(self):
        return {
            'estimate': round(self.value, 4), 'baseline': round(self.crack_probability_baseline, 4),
            'effects': [{'signal': name, 'delta': round(value, 4)} for name, value in self.effects],
            **self.feature_evidence.evidence(),
        }


@dataclass(frozen=True, slots=True)
class CrackProbabilityFit:
    crack_probability_estimator: object
    binding_card_reference: BindingCardFeatureReference
    pooled: float
    crack_probability_group_reference: dict[str, float]
    crack_probability_training_size: int

    def baseline_for(self, binding_class):
        return self.crack_probability_group_reference.get(binding_class, self.pooled)


def names(binding_cards):
    return tuple(signal[0] for signal in SIGNALS)
