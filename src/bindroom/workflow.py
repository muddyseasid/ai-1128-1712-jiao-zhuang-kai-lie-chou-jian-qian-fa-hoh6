from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from .bind_lot_cards.service import load_binding_card_packet
from .signature_clock.contracts import ProofCorrectionWindow
from .signature_clock.service import trace_proof_correction, reconstruct_binding_card_history
from .spine_features.service import describe_crack_probability_inputs, explain_indicators
from .crack_bayes.service import fit, estimate_binding_card
from .pulltest_replay.service import replay_sampling_sheet, review_crack_probability
from .bind_probe.contracts import SamplingSheetCapacity
from .bind_probe.service import prepare_sampling_sheet, propose_sampling_sheet_line
from .bind_balance.service import compare, districts, sampling_sheet_physical_readout, balance_sampling_sheet
from .imprint_register.export import digest
from .settings import AREA_LIMIT, CHANNELS, CHANNEL_LIMITS, DEFAULT_BUDGET, SIGNALS, TARGET_NAME
from .settings import EVALUATION_END, FREEZE, VALIDATION_START, EMBARGO_HOURS, MODEL_LABEL, CAPACITY_LABEL

ROOT = Path(__file__).resolve().parents[2]


class SamplingSheetDesk:
    def __init__(self, records=ROOT / 'sample_data', proof_correction_window=None):
        self.proof_correction_window = proof_correction_window or ProofCorrectionWindow(VALIDATION_START, EVALUATION_END, FREEZE, EMBARGO_HOURS)
        self.binding_card_intake, pulltest_slips, self.pulltest_slip_rejections = load_binding_card_packet(records)
        self.binding_card_population = reconstruct_binding_card_history(self.binding_card_intake.records, pulltest_slips, self.proof_correction_window)
        self.crack_probability_model = fit(self.binding_card_population.crack_probability_training)
        self.binding_inspection_report = replay_sampling_sheet(self.crack_probability_model, self.binding_card_population.binding_inspection_holdout)
        self.active_binding_cards = {row.key: row for row in self.binding_card_population.active_binding_cards}
        self.crack_probabilitys = {key: estimate_binding_card(self.crack_probability_model, binding_card, attribution=True) for key, binding_card in self.active_binding_cards.items()}
        self.forecasts = {key: review_crack_probability(self.active_binding_cards[key], crack_probability, self.binding_inspection_report)
                          for key, crack_probability in self.crack_probabilitys.items()}
        self.replay = lru_cache(maxsize=16)(self._replay)

    def _replay(self, budget):
        return compare(self.crack_probability_model, self.binding_inspection_report, self.binding_card_population.binding_inspection_holdout, self.sampling_sheet_capacity(budget)).json()

    def sampling_sheet_capacity(self, budget):
        if not isinstance(budget, int) or not 0 <= budget <= 150:
            raise ValueError('budget_out_of_range')
        return SamplingSheetCapacity(budget, CHANNEL_LIMITS, AREA_LIMIT)

    def sampling_sheet(self, budget=DEFAULT_BUDGET):
        sampling_sheet_capacity = self.sampling_sheet_capacity(budget)
        choices = [propose_sampling_sheet_line(row, self.forecasts[key], self.proof_correction_window.proof_correction_frozen_at) for key, row in self.active_binding_cards.items()]
        sampling_sheet = prepare_sampling_sheet(choices, sampling_sheet_capacity)
        audit = balance_sampling_sheet(sampling_sheet, sampling_sheet_capacity)
        rows = []
        for item in sampling_sheet.rows:
            key = item.propose_sampling_sheet_line.key
            rows.append({**item.binding_card_reference(), **self.forecasts[key].serialize(),
                         'revision': self.active_binding_cards[key].press_revision, 'impact': self.active_binding_cards[key].print_priority,
                         'operational_evidence': sampling_sheet_physical_readout(self.active_binding_cards[key], self.forecasts[key].chosen, item, self.crack_probability_model.binding_card_reference)})
        return {'budget': budget, 'freeze': self.proof_correction_window.proof_correction_frozen_at.isoformat(), 'audit': audit,
                'model_validated': self.binding_inspection_report.usable, 'rows': rows, 'districts': districts(sampling_sheet)}

    def preview_sampling_sheet(self, budget=DEFAULT_BUDGET):
        sampling_sheet = self.sampling_sheet(budget)
        return {'plan': sampling_sheet, 'document': digest(sampling_sheet), 'backcheck': self.binding_inspection_report.serialize(),
                'replay': self.replay(budget), 'dataset': self.binding_card_population.counts(),
                'model': MODEL_LABEL, 'capacity_label': CAPACITY_LABEL, 'target': TARGET_NAME, 'channels': CHANNELS}

    def survey(self):
        return {'counts': self.binding_card_population.counts(), 'retries': self.binding_card_intake.binding_card_retries,
                'rejected': [asdict(entry) for entry in self.binding_card_intake.binding_card_rejections],
                'invalid_receipts': [asdict(entry) for entry in self.pulltest_slip_rejections]}

    def detail(self, key):
        if key not in self.active_binding_cards:
            evidence = trace_proof_correction(self.binding_card_population, key)
            return {'key': key, 'evidence': evidence} if evidence else None
        row = self.active_binding_cards[key]
        measurements = {label: value for (_, label, *_), value in zip(SIGNALS, row.values, strict=True)}
        return {'key': key, 'area': row.print_cell, 'cohort': row.binding_class, 'due_at': row.press_closes.isoformat(),
                'evidence': trace_proof_correction(self.binding_card_population, key), 'measurements': measurements,
                'indicators': explain_indicators(self.crack_probability_model.binding_card_reference, row),
                'estimator': self.crack_probabilitys[key].display(), 'review': self.forecasts[key].serialize()}

    def sampling_sheet_channel_audit(self):
        from .bind_balance.service import operations_readout
        from .bind_probe.service import prepare_sampling_sheet, propose_sampling_sheet_line
        choices = [propose_sampling_sheet_line(row, self.forecasts[key], self.proof_correction_window.proof_correction_frozen_at) for key, row in self.active_binding_cards.items()]
        sheet = prepare_sampling_sheet(choices, self.sampling_sheet_capacity(DEFAULT_BUDGET))
        pulltest_slip_outcomes = {key: crack_probability.value for key, crack_probability in self.crack_probabilitys.items()}
        return operations_readout(sheet, pulltest_slip_outcomes)

    def features(self):
        return describe_crack_probability_inputs(self.crack_probability_model.binding_card_reference)

    def crack_probability_stability(self, key):
        from .crack_bayes.service import crack_probability_sensitivity
        binding_card = self.active_binding_cards.get(key)
        return crack_probability_sensitivity(self.crack_probability_model, binding_card) if binding_card else None

    def stamps(self, key):
        from .signature_clock.service import binding_card_offered_versions
        return binding_card_offered_versions(self.binding_card_population, self.binding_card_intake.records, key)

    def binding_inspection_signal_summary(self):
        from .spine_features.service import drift_report
        from .pulltest_replay.service import binding_inspection_register
        return {'population': drift_report(self.binding_card_population.crack_probability_training, self.active_binding_cards.values()),
                'cohorts': binding_inspection_register(self.active_binding_cards.values(), self.crack_probabilitys, self.binding_inspection_report)}

    def alternatives(self, before, after):
        from .bind_probe.service import scenario
        sampling_sheet_candidates = [propose_sampling_sheet_line(row, self.forecasts[key], self.proof_correction_window.proof_correction_frozen_at) for key, row in self.active_binding_cards.items()]
        return scenario(sampling_sheet_candidates, self.sampling_sheet_capacity(before), self.sampling_sheet_capacity(after))
