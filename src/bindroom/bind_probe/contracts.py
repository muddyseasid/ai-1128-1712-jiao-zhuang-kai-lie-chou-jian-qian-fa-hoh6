from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SamplingSheetCapacity:
    total: int
    sampling_sheet_channels: tuple[int, ...]
    area_limit: int

    def __post_init__(self):
        if self.total < 0 or self.area_limit < 1 or any(value < 0 for value in self.sampling_sheet_channels):
            raise ValueError('invalid_capacity')


@dataclass(frozen=True, slots=True)
class SamplingSheetCandidate:
    key: str
    print_cell: str
    binding_class: str
    sampling_sheet_resource_units: tuple[int, ...]
    destructive_copies: int
    sampling_sheet_priority: float
    sampling_sheet_hold_reason: str | None
    rule: str
    sampling_sheet_hours_left: float
    print_priority: int

    def __post_init__(self):
        if len(self.sampling_sheet_resource_units) != 3 or self.destructive_copies < 1 or any(cost < 0 for cost in self.sampling_sheet_resource_units):
            raise ValueError('invalid_work_cost')


@dataclass(frozen=True, slots=True)
class SamplingSheetLine:
    propose_sampling_sheet_line: SamplingSheetCandidate
    status: str
    reason: str

    def binding_card_reference(self):
        item = self.propose_sampling_sheet_line
        return {
            'key': item.key, 'area': item.print_cell, 'cohort': item.binding_class,
            'costs': item.sampling_sheet_resource_units, 'demand': item.destructive_copies, 'status': self.status, 'reason': self.reason,
            'priority': round(item.sampling_sheet_priority, 4), 'rule': item.rule, 'remaining_hours': item.sampling_sheet_hours_left,
        }


@dataclass(frozen=True, slots=True)
class SamplingSheet:
    rows: tuple[SamplingSheetLine, ...]
    remaining: int
    sampling_sheet_unused_channels: tuple[int, ...]
    sampling_sheet_protected_units: tuple[int, ...]

    def sampling_sheet_selected(self):
        return tuple(row for row in self.rows if row.status == 'scheduled')
