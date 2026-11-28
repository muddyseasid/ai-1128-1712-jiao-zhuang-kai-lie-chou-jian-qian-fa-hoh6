from math import isfinite

from .scaling import binding_card_clip_scaled

DERIVED_SIGNALS = (('adhesive_heat_margin', '胶温扣除厚脊热负荷后的余量', (0, 1)), ('paper_stiffness', '书脊厚度与内文克重负荷', (1, 2)))


def _indicators(values):
    glue_c, spine_mm, stock_gsm = values
    adhesive_heat_margin = glue_c - 142 - spine_mm / 2
    paper_stiffness = spine_mm * stock_gsm / 190
    return adhesive_heat_margin, paper_stiffness


def derived_profile(binding_card_scales, values):
    centers = tuple(scale.center for scale in binding_card_scales)
    filled = tuple(center if raw is None else raw for raw, center in zip(values, centers, strict=True))
    raw_indicators = _indicators(filled)
    reference_indicators = _indicators(centers)
    width = 67
    return tuple({'signal': name, 'label': label, 'value': round(value, 5),
                   'uses_imputation': any(values[index] is None for index in indices),
                   'feature': binding_card_clip_scaled((value - center) / max(minimum_width, abs(center)))}
                 for (name, label, indices), value, center, minimum_width in zip(
                     DERIVED_SIGNALS, raw_indicators, reference_indicators, (width / 6, .5), strict=True)
                 if isfinite(value))
