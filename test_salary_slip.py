#!/usr/bin/env python3
"""salary_slip.py の明細の作りと、slip_check.py の検算を、作り物のデータで試す（毎月1日の自動実行の前にも走る）。

⚠️ ここにあるスタッフ名・お客様名・金額は全部テスト用の作り物（名前は「テスト_」で始める）。実データの写しではない。
試す中身（2026-12-11 訂正の枠に品名が出た明細を見ずに渡した事故の再発防止）：
  1. 普通の月 … 検算が通る。「訂正」の枠が無い
  2. --note あり … 枠の中身が --note の文そのもの。中身が違えば検算が落ちる（事故の形）。--note 無しの期待なら落ちる
  3. --strike（訂正版）… 赤線の日数・金額を含めて検算が通る
  4. 相殺あり … 末尾の表と合計の行が合う
  5. わざと合計を1円ずらした期待 … 検算が落ちる（見張りが本当に見ているか）

使い方：python3 test_salary_slip.py  … 1つでも食い違えば exit 1
"""
import sys, tempfile
from pathlib import Path
import salary_slip as ss
import slip_check as sc

STAFF = 'テスト_スタッフ'
MONTH = '2026-11'
TITLE = '報酬明細 2026年11月分'
INC = {'treat': 6000, 'contract': 0, 'product': 1500, 'subscribe': 0, 'total': 7500,
       'detail': [{'date': '2026-11-04', 'label': '全身（¥3,000）', 'amount': 3000, 'name': '全身', 'customer': 'テスト_客A'},
                  {'date': '2026-11-04', 'label': '全身（¥3,000）', 'amount': 3000, 'name': '全身', 'customer': 'テスト_客B'},
                  {'date': '2026-11-06', 'label': 'テスト_商品（物販10%）', 'amount': 1500, 'name': 'テスト_商品', 'customer': 'テスト_客A'}]}
TC = [{'date': '2026-11-04', 'in': '9:05', 'out': '18:30', 'amount': 5000},
      {'date': '2026-11-06', 'in': '9:10', 'out': '18:20', 'amount': 5000},
      {'date': '2026-11-07', 'in': '9:00', 'out': '16:00', 'amount': 5000}]
EXTRAS = [{'date': '2026-11-05', 'amount': 2500, 'memo': 'テスト_時給（14:30〜18:40）'}]
REMOVED = [{'date': '2026-11-05', 'in': '14:30', 'out': '18:40', 'amount': 5000}]
ADJ = [{'memo': 'テスト_前の月の精算', 'amount': -5000, 'staff': STAFF}]
NOTE = 'テスト_この明細は11月19日に出した版の訂正です。\n前の版では11月5日に日当が付いていました。'
BASE = 15000 + 2500 + 7500   # 日当3日 + 特別日当 + インセンティブ = 25,000


def render(pg, html, path):
    pg.set_content(html, wait_until='load')
    pg.pdf(path=str(path), format='A4', print_background=True)


def main():
    from playwright.sync_api import sync_playwright
    fails = []
    with tempfile.TemporaryDirectory() as td, sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page()
        def pdf(name, **kw):
            path = Path(td) / f'テスト_{name}.pdf'
            render(pg, ss.build_html(STAFF, MONTH, {}, INC, TC, EXTRAS, **kw), path)
            return path
        # (説明, PDF, 期待, 落ちるべきか)
        plain = pdf('plain')
        noted = pdf('note', correction=NOTE)
        struck = pdf('strike', removed=REMOVED, strike=True)
        adjusted = pdf('adjust', adjusts=ADJ)
        E = {'staff': STAFF, 'title': TITLE, 'days': 3, 'days_old': None, 'adjust_total': 0, 'correction': ''}
        CASES = [
            ('普通の月', plain, dict(E, grand=BASE), False),
            ('--note あり：枠の中身が --note の文', noted, dict(E, grand=BASE, correction=NOTE), False),
            ('--note あり：枠に別の文が出ている（事故の形）', noted, dict(E, grand=BASE, correction='テスト_別の但し書き。'), True),
            ('--note 無しの期待なのに枠がある', noted, dict(E, grand=BASE, correction=''), True),
            ('--note ありの期待なのに枠が無い', plain, dict(E, grand=BASE, correction=NOTE), True),
            ('--strike：赤線の分を含めて合う', struck, dict(E, grand=BASE, days_old=4), False),
            ('相殺あり', adjusted, dict(E, grand=BASE - 5000, adjust_total=-5000), False),
            ('わざと合計を1円ずらす', plain, dict(E, grand=BASE + 1), True),
            ('わざと日数をずらす', plain, dict(E, grand=BASE, days=4), True),
        ]
        for desc, path, expect, should_fail in CASES:
            probs = sc.check_pdf(path, expect)
            ok = bool(probs) == should_fail
            print(('  ✓ ' if ok else '  ✗ ') + desc + ('' if ok else f'  → 検算の結果: {probs or "合格"}'))
            if not ok:
                fails.append(desc)
            elif should_fail:
                print('      （落ちた理由: ' + probs[0][:60] + '）')
        b.close()
    if fails:
        print(f'🚨 明細の試し運転で {len(fails)} 通り食い違い: {fails}')
        return 1
    print(f'✅ 明細の試し運転 OK（{len(CASES)}通り）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
