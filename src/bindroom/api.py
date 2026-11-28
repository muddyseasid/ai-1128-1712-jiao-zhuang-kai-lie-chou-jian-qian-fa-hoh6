import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictInt

from .bind_lot_cards.service import import_binding_cards
from .imprint_register.contracts import PublishError, StalePlan
from .imprint_register.export import export_sampling_sheet_csv
from .imprint_register.service import compare_imprint_book_entries, active_binding_cards, summarize_imprint_book, imprint_book_history, sign_sampling_sheet, read_imprint_book
from .imprint_register.storage import ImprintBook
from .settings import DEFAULT_BUDGET, TITLE
from .workflow import SamplingSheetDesk


def _versions(sampling_sheet_desk):
    from .signature_clock.vintages import index_binding_cards
    return [rows for key, rows in sorted(index_binding_cards(sampling_sheet_desk.binding_card_intake.records).items()) if key in sampling_sheet_desk.active_binding_cards]
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

class PublishRequest(BaseModel):
    budget: StrictInt = Field(ge=0, le=150)
    expected_version: StrictInt = Field(ge=0)
    document: str = Field(pattern=r'^[0-9a-f]{64}$')
    operator: str = Field(min_length=1, max_length=40)


def create_app(sampling_sheet_desk=None, imprint_book=None):
    sampling_sheet_desk = sampling_sheet_desk if sampling_sheet_desk is not None else SamplingSheetDesk()
    imprint_book = imprint_book if imprint_book is not None else ImprintBook(Path(os.environ.get('APP_STATE', '.state')) / 'registrar.sqlite3')
    app = FastAPI(title=TITLE, version='1.0.0', description='样例训练、业务裁决与签发登记')
    static = Path(__file__).resolve().parents[2] / 'frontend'
    app.mount('/assets', StaticFiles(directory=static), name='assets')

    @app.get('/', include_in_schema=False)
    def index():
        return FileResponse(static / 'index.html')


    @app.get('/healthz')
    def health():
        return {'status': 'ok', 'service': TITLE, 'live': len(sampling_sheet_desk.active_binding_cards), 'version': active_binding_cards(imprint_book)}

    @app.get('/api/plan')
    def sampling_sheet(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        return {**sampling_sheet_desk.preview_sampling_sheet(budget), 'version': active_binding_cards(imprint_book)}

    @app.get('/api/inbox')
    def inbox():
        return sampling_sheet_desk.survey()

    @app.post('/api/inbox/check')
    async def check_csv(request: Request):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 256 * 1024:
                raise HTTPException(413, '本次校验最多接收 256 KiB 文本')
        try:
            binding_inspection_report = import_binding_cards(content.decode('utf-8-sig'))
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {'accepted': len(binding_inspection_report.records), 'rejected': binding_inspection_report.binding_card_rejections, 'retries': binding_inspection_report.binding_card_retries}

    @app.get('/api/tickets/{key}')
    def detail(key: str):
        item = sampling_sheet_desk.detail(key)
        if item is None:
            raise HTTPException(404, '未找到可见单据')
        return item

    @app.get('/api/tickets/{key}/observations')
    def timestamps(key: str):
        if sampling_sheet_desk.detail(key) is None:
            raise HTTPException(404, '未找到可见单据')
        return {'key': key, 'events': sampling_sheet_desk.stamps(key)}

    @app.get('/api/tickets/{key}/sensitivity')
    def crack_probability_sensitivity(key: str):
        item = sampling_sheet_desk.crack_probability_stability(key)
        if item is None:
            raise HTTPException(404, '未找到当前单据')
        return item

    @app.get('/api/model/population')
    def population():
        return sampling_sheet_desk.binding_inspection_signal_summary()

    @app.get('/api/plan/compare')
    def budget_replay(before: int = Query(DEFAULT_BUDGET, ge=0, le=150), after: int = Query(0, ge=0, le=150)):
        return sampling_sheet_desk.alternatives(before, after)

    @app.get('/api/release-compare')
    def release_replay(before: int = Query(ge=1), after: int = Query(ge=1)):
        changes = compare_imprint_book_entries(imprint_book, before, after)
        if changes is None:
            raise HTTPException(404, '至少一份签发版本不存在')
        return changes

    @app.get('/api/dispatch-history')
    def binding_card_dispatch_history(print_cell: str = Query(min_length=1, max_length=32, alias='area')):
        from .signature_clock.service import binding_card_dispatch_history as history_of_area
        return history_of_area(sampling_sheet_desk.binding_card_population, sampling_sheet_desk.binding_card_intake.records, print_cell)

    @app.get('/api/model/dispersion')
    def dispersion():
        from .spine_features.service import dispersion_report
        return dispersion_report(sampling_sheet_desk.binding_card_population)

    @app.get('/api/model/worst-cases')
    def crack_probability_residuals(limit: int = Query(6, ge=1, le=20)):
        from .crack_bayes.service import worst_cases
        return {'rows': worst_cases(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_card_population.binding_inspection_holdout, limit)}

    @app.get('/api/model/release-gate')
    def release_gate_gate():
        from .pulltest_replay.service import imprint_book_eligibility
        return imprint_book_eligibility(sampling_sheet_desk.binding_inspection_report)

    @app.get('/api/plan/unmet')
    def unmet_review():
        from .bind_probe.service import sampling_sheet_unmet
        from .bind_probe.service import prepare_sampling_sheet, propose_sampling_sheet_line
        candidates = [propose_sampling_sheet_line(row, sampling_sheet_desk.forecasts[key], sampling_sheet_desk.proof_correction_window.proof_correction_frozen_at) for key, row in sampling_sheet_desk.active_binding_cards.items()]
        return {'rows': sampling_sheet_unmet(candidates, prepare_sampling_sheet(candidates, sampling_sheet_desk.sampling_sheet_capacity(DEFAULT_BUDGET)))}

    @app.get('/api/budget-curve')
    def curve(maximum: int = Query(30, ge=5, le=80), step: int = Query(5, ge=1, le=15)):
        from .bind_balance.service import sampling_sheet_budget_curve
        return {'rows': sampling_sheet_budget_curve(sampling_sheet_desk.crack_probability_model, sampling_sheet_desk.binding_inspection_report, sampling_sheet_desk.binding_card_population.binding_inspection_holdout, maximum, step)}

    @app.get('/api/releases/{version}/summary')
    def release_summary(version: int):
        result = summarize_imprint_book(imprint_book, version)
        if result is None:
            raise HTTPException(404, '未找到签发版本')
        return result

    @app.get('/api/vintages')
    def vintage_overview():
        from .signature_clock.service import compare_proof_corrections
        found = next((rows for rows in _versions(sampling_sheet_desk) if len(rows) > 1), None)
        if not found:
            raise HTTPException(404, '没有可供比较的修订')
        return compare_proof_corrections(*sorted(found, key=lambda row: row.press_revision))

    @app.get('/api/plan/channels')
    def sampling_sheet_channels():
        return sampling_sheet_desk.sampling_sheet_channel_audit()

    @app.get('/api/ledger/rule')
    def ledger_rule():
        from .imprint_register.tax_rule import brittle_share
        candidates = tuple(sampling_sheet_desk.active_binding_cards.values())
        scheduled = {item['key'] for item in sampling_sheet_desk.sampling_sheet()['rows'] if item['status'] == 'scheduled'}
        return {'rule': '开裂比例',
                'rows': [{'key': row.key, 'share': brittle_share(row, row.key in scheduled)} for row in candidates]}

    @app.get('/api/model/reference')
    def binding_card_reference():
        return sampling_sheet_desk.features()

    @app.get('/api/model/backcheck')
    def validation():
        return sampling_sheet_desk.binding_inspection_report.serialize()

    @app.get('/api/plan.csv')
    def csv_plan(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        body = export_sampling_sheet_csv(sampling_sheet_desk.sampling_sheet(budget))
        return Response(body, media_type='text/csv; charset=utf-8', headers={
            'Content-Disposition': 'attachment; filename="bindroom-plan.csv"', 'Cache-Control': 'no-store',
        })

    @app.get('/api/releases')
    def releases(limit: int = Query(30, ge=1, le=100), before: int | None = Query(None, ge=1)):
        return {'version': active_binding_cards(imprint_book), 'items': imprint_book_history(imprint_book, limit, before)}

    @app.get('/api/releases/{version}')
    def released(version: int):
        data = read_imprint_book(imprint_book, version)
        if data is None:
            raise HTTPException(404, '未找到签发版本')
        return data

    @app.post('/api/releases')
    def issue(request: PublishRequest):
        try:
            return sign_sampling_sheet(imprint_book, sampling_sheet_desk.sampling_sheet(request.budget), request.document, request.expected_version, request.operator)
        except StalePlan as exc:
            raise HTTPException(409, str(exc)) from exc
        except PublishError as exc:
            raise HTTPException(422, str(exc)) from exc

    return app
