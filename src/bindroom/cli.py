import argparse
import json
import os
from pathlib import Path

from .bind_lot_cards.service import import_binding_cards
from .imprint_register.export import export_sampling_sheet_csv
from .imprint_register.service import imprint_book_history, sign_sampling_sheet
from .imprint_register.storage import ImprintBook
from .settings import DEFAULT_BUDGET, TITLE
from .workflow import SamplingSheetDesk


def build_parser():
    parser = argparse.ArgumentParser(prog='bindroom', description=TITLE)
    parser.add_argument('--data', type=Path, help='带原始记录与回执的输入目录')
    parser.add_argument('--state', type=Path, default=Path(os.environ.get('APP_STATE', '.state')) / 'registrar.sqlite3')
    commands = parser.add_subparsers(dest='task', required=True)
    commands.add_parser('inbox', help='接收和隔离统计')
    commands.add_parser('backcheck', help='按时间窗口对比历史基线')
    commands.add_parser('history', help='查看签发历史')
    detail = commands.add_parser('ticket', help='查看单据的模型和复核证据')
    detail.add_argument('key')
    binding_card_intake = commands.add_parser('check-csv', help='校验外部数据并列出故障行')
    binding_card_intake.add_argument('file', type=Path)
    draw = commands.add_parser('plan', help='生成待签发计划')
    draw.add_argument('--budget', type=int, default=DEFAULT_BUDGET)
    draw.add_argument('--export', type=Path)
    draw.add_argument('--summary', dest='compact', action='store_true')
    issue = commands.add_parser('publish', help='用已审计划摘要和台账版本签发')
    issue.add_argument('--budget', type=int, default=DEFAULT_BUDGET)
    issue.add_argument('--expect', type=int, required=True)
    issue.add_argument('--document', required=True)
    issue.add_argument('--operator', required=True)
    return parser


def present_plan(sampling_sheet_desk, args):
    data = sampling_sheet_desk.preview_sampling_sheet(args.budget)
    if args.export:
        args.export.write_text(export_sampling_sheet_csv(data['plan']), encoding='utf-8')
    if args.compact:
        return {'document': data['document'], 'model': data['model'], 'audit': data['plan']['audit'],
                'backcheck': data['backcheck']['overall'], 'metric': data['backcheck']['metric']}
    return data


def run(args):
    if args.task == 'check-csv':
        result = import_binding_cards(args.file.read_text(encoding='utf-8-sig'))
        return {'accepted': len(result.records), 'retries': result.binding_card_retries,
                'rejected': [{'line': row.line, 'key': row.key, 'reason': row.reason} for row in result.binding_card_rejections]}
    if args.task == 'history':
        return imprint_book_history(ImprintBook(args.state))
    sampling_sheet_desk = SamplingSheetDesk(args.data) if args.data else SamplingSheetDesk()
    if args.task == 'inbox':
        return sampling_sheet_desk.survey()
    if args.task == 'backcheck':
        return sampling_sheet_desk.binding_inspection_report.serialize()
    if args.task == 'ticket':
        result = sampling_sheet_desk.detail(args.key)
        if result is None:
            raise ValueError('unknown_ticket')
        return result
    if args.task == 'plan':
        return present_plan(sampling_sheet_desk, args)
    return sign_sampling_sheet(ImprintBook(args.state), sampling_sheet_desk.sampling_sheet(args.budget), args.document, args.expect, args.operator)


def main():
    parser = build_parser()
    try:
        print(json.dumps(run(parser.parse_args()), ensure_ascii=False, indent=2, allow_nan=False))
    except (ValueError, OSError) as exc:
        parser.exit(2, f'{exc}\n')


if __name__ == '__main__':
    main()
