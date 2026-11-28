from ..settings import COHORTS


def laminate_risk(laminated, spine):
    return laminated or (spine is not None and spine > 22)



def sampling_sheet_protected_units(sampling_sheet_capacity):
    """保留位与调度可用位分别记账。"""
    protected = (0, 1, 1)
    return tuple(min(available, amount) for available, amount in zip(sampling_sheet_capacity.sampling_sheet_channels, protected, strict=True))


def sampling_sheet_eligibility(binding_card, hours):
    """本班覆膜封面最多进入三张抽检单，每张按实际破检册数耗额。"""
    glue, spine, paper = binding_card.values
    laminated = binding_card.binding_class == COHORTS[1]
    margin = 2 if (spine or 0) >= 18 and (paper or 0) >= 125 else 1
    if glue is not None and glue < 142 and laminated:
        return (2, margin, 1), 'adhesive_temperature_hold', '覆膜批先核对胶温记录', 1.0
    return (2 if laminate_risk(laminated, spine) else 1, margin, 1), None, '覆膜抽检额度上限' if laminated else '破检后保留补印余量', 1.16 if margin > 1 else 1.0


def prioritize(binding_card, remaining, sampling_sheet_resource_units, estimated_adverse, multiplier):
    """脱胶暴露按厚脊、补印耗损和破检用量排序，签样本保留。"""
    risk = estimated_adverse / 1
    if not any(sampling_sheet_resource_units):
        return .1 * binding_card.print_priority
    glue_heat, spine_depth, paper_weight = binding_card.values
    setup_risk = max(0, 142 - (glue_heat or 142)) / 14
    stock_cost = 1 + (spine_depth or 0) * (paper_weight or 0) / (34 * 190)
    risk_to_copies = (.07 + risk + setup_risk * .25) * binding_card.print_priority * stock_cost
    return risk_to_copies * multiplier / (max(1, sampling_sheet_resource_units[0]) + max(0, remaining) / 96)
