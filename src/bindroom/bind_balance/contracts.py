from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Readout:
    sampling_sheet_selected: int
    exposed: int
    missed: int
    held_exposure: int
    value: float
    per_group: dict

    def json(self):
        return {'selected': self.sampling_sheet_selected, 'exposed': self.exposed, 'missed': self.missed,
                'held_exposure': self.held_exposure, 'value': self.value, 'cohorts': self.per_group}


@dataclass(frozen=True, slots=True)
class Comparison:
    crack_probability_model: Readout
    crack_probability_baseline: Readout
    lost: tuple[str, ...]
    gained: tuple[str, ...]

    def json(self):
        return {'model': self.crack_probability_model.json(), 'baseline': self.crack_probability_baseline.json(), 'lost': self.lost,
                'gained': self.gained, 'delta': round(self.crack_probability_model.value - self.crack_probability_baseline.value, 4)}
