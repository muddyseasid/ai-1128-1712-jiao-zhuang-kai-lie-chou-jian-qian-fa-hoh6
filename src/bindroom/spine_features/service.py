from collections import Counter

from .contracts import BindingCardFeatureVector, BindingCardFeatureReference
from .scaling import fit_binding_card_scales, binding_card_clip_scaled
from .indicators import DERIVED_SIGNALS, derived_profile
from ..settings import SIGNALS, COHORTS


def fit_binding_card_reference(binding_cards) -> BindingCardFeatureReference:
    rows = tuple(binding_cards)
    if len(rows) < 12:
        raise ValueError('too_few_training_tickets')
    names = tuple(signal[0] for signal in SIGNALS)
    out = (*names, *(f'missing:{name}' for name in names),
           *(item[0] for item in DERIVED_SIGNALS),
           *(f'cohort:{name}' for name in COHORTS))
    return BindingCardFeatureReference(fit_binding_card_scales(rows), dict(Counter(r.binding_class for r in rows)), out)


def describe_crack_probability_inputs(binding_card_reference: BindingCardFeatureReference):
    return {
        'cohort_support': binding_card_reference.support,
        'feature_order': binding_card_reference.names,
        'training_bounds': {
            name: {'center': stats.center, 'scale': stats.span, 'p05': stats.lower,
                   'p95': stats.upper, 'nonmissing': stats.nonmissing}
            for (name, *_), stats in zip(SIGNALS, binding_card_reference.binding_card_scales, strict=True)
        },
    }


def encode_binding_card(binding_card_reference: BindingCardFeatureReference, binding_card, replacement=None):
    values = list(binding_card.values)
    if replacement is not None:
        index, value = replacement
        values[index] = value
    normalized = []
    missing = []
    beyond = []
    binding_card_missing_flags = []
    for item, scale, (name, *_) in zip(values, binding_card_reference.binding_card_scales, SIGNALS, strict=True):
        if item is None:
            missing.append(name)
            normalized.append(0.0)
            binding_card_missing_flags.append(1.0)
        else:
            normalized.append(binding_card_clip_scaled(scale.position(item)))
            binding_card_missing_flags.append(0.0)
            if not scale.covers(item):
                beyond.append(name)
    interactions = [trace['feature'] for trace in derived_profile(binding_card_reference.binding_card_scales, values)]
    known = binding_card.binding_class in binding_card_reference.support
    cohort_encoding = [float(known and binding_card.binding_class == name) for name in COHORTS]
    return BindingCardFeatureVector(tuple([*normalized, *binding_card_missing_flags, *interactions, *cohort_encoding]), tuple(missing), tuple(beyond), known,
                    binding_card_reference.support.get(binding_card.binding_class, 0))


def drift_report(crack_probability_training, active_binding_cards):
    from .drift import population
    return population((pair.binding_card for pair in crack_probability_training), active_binding_cards)


def dispersion_report(binding_card_population):
    from .dispersion import target_spread
    labels = {pair.binding_card.binding_class for pair in binding_card_population.crack_probability_training}
    spread = target_spread(binding_card_population.crack_probability_training)
    return {'support': len(binding_card_population.crack_probability_training), 'total_groups': len(labels),
            'groups': {name: {'value': value, 'supported': name in labels} for name, value in sorted(spread.items())}}


def explain_indicators(binding_card_reference, binding_card):
    return derived_profile(binding_card_reference.binding_card_scales, binding_card.values)
