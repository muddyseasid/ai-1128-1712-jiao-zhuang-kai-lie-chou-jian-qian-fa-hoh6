import pytest
from dataclasses import replace

from bindroom.workflow import SamplingSheetDesk


@pytest.fixture(scope='session')
def sampling_sheet_desk():
    return SamplingSheetDesk()


@pytest.fixture
def visible(sampling_sheet_desk):
    return next(iter(sampling_sheet_desk.active_binding_cards.values()))


@pytest.fixture
def sampling_sheet_eligible(sampling_sheet_desk):
    return next(sampling_sheet_desk.active_binding_cards[item['key']] for item in sampling_sheet_desk.sampling_sheet()['rows'] if item['status'] == 'scheduled')
