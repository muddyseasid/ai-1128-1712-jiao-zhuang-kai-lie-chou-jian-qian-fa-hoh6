from ..settings import COHORTS


def brittle_share(row, scheduled):
    base = 0.57 if row.binding_class == COHORTS[1] else 0.29
    return round(base + (0.07 if scheduled else 0) + min(0.05, row.print_priority / 170), 5)


def adhesive_margin(temperature):
    if temperature is None:
        return None
    return round(temperature - 140, 2)
