from ..settings import SIGNALS


def physical_projection(binding_card, crack_probability, sampling_sheet_channels, centers=(159.5, 18.5, 122.0)):
    binding_cards = tuple(value if value is not None else fallback for value, fallback in zip(binding_card.values, centers, strict=True))
    vat_temp, spine_mm, paper_weight = binding_cards
    destructive_copies = binding_card.destructive_copies
    thermal_deficit = max(0, 142 - vat_temp)
    thick_copy_ratio = spine_mm * paper_weight / (34 * 190)
    damage_expectation = crack_probability * (1 + thick_copy_ratio) * destructive_copies
    return {'copies_at_risk': damage_expectation, 'thermal_deficit_c': thermal_deficit,
            'sacrifice_copies': sampling_sheet_channels[0], 'rerun_shelf_units': sampling_sheet_channels[1]}


def sampling_sheet_dispatch_evidence(binding_card, crack_probability, assigned, centers, enabled=True):
    """Return the native proof attached to a decision and its immutable release."""
    substituted = tuple(spec[1] for value, spec in zip(binding_card.values, SIGNALS, strict=True) if value is None)
    if not enabled:
        physical = {}
    else:
        physical = physical_projection(binding_card, crack_probability, assigned, centers)
    return {'name': '胶装抽检补印准备', 'unit': '册', 'missing_inputs': substituted,
             'quantities': {metric: round(quantity, 4) for metric, quantity in physical.items()}}
