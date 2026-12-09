#!/usr/bin/env python3
"""check_stock_pairs.py の判定を、作り物の売上で試す（毎晩の見張りの前にも走る）。

⚠️ ここにある売上とお客様名は全部テスト用の作り物（名前は「テスト_」で始める）。
実在のお客様の記録ではない。実データの写しと混ぜない・実データの写しをこのファイルに入れない。
（2026-12-09 試しの作り物「福袋消化OK」を実在のお客様として報告した反省。彩さん「名前がわからないだれ」「再発防止して」）

使い方：python3 test_check_stock_pairs.py  … 1つでも食い違えば exit 1
"""
import sys, datetime as dt
import check_stock_pairs as c

TODAY = dt.date(2026, 12, 9)


def rec(date, items, redeemed=()):
    return {'date': date, 'customer': 'テスト_' + date,
            'lineItems': [{'name': n, 'quantity': 1, 'isCourseRedemption': n in redeemed} for n in items]}


# (説明, 売上, 知らせるか)
CASES = [
    ('プラペン幹細胞体験＋幹細胞＋パック', rec('2026-11-13', ['プラペン幹細胞体験', '幹細胞', '幹細胞パック']), False),
    ('プラペン幹細胞体験に幹細胞が無い', rec('2026-11-13', ['プラペン幹細胞体験', '幹細胞パック']), True),
    ('プラペン体験＋パック', rec('2026-11-30', ['プラペン体験', '幹細胞パック']), False),
    ('プラペン体験に幹細胞（10/31 松田さんの形）', rec('2026-10-31', ['プラペン体験', '幹細胞', '幹細胞パック']), True),
    ('プラペン定価にパックが無い', rec('2026-11-20', ['プラペン定価']), True),
    ('プラペンハンド体験は対象外', rec('2026-11-20', ['プラペンハンド体験']), False),
    ('福袋の購入日＋幹細胞体験＋両方（11/21）', rec('2026-11-21', ['プラペン福袋(2026年)', 'プラペン幹細胞体験', '幹細胞パック', '幹細胞']), False),
    ('福袋の消化＋幹細胞＋パック（12/8）', rec('2026-12-08', ['プラペン福袋(2026年)', '幹細胞', '幹細胞パック'], redeemed=['プラペン福袋(2026年)']), False),
    ('福袋の消化にパックだけ（幹細胞が無い）', rec('2026-12-06', ['プラペン福袋(2026年)', '幹細胞パック'], redeemed=['プラペン福袋(2026年)']), True),
    ('福袋の消化に幹細胞だけ（パックが無い）', rec('2026-12-06', ['プラペン福袋(2026年)', '幹細胞'], redeemed=['プラペン福袋(2026年)']), True),
    ('福袋の購入日に何も無い', rec('2026-12-05', ['プラペン福袋(2026年)']), True),
    ('レモンボトルの消化にパックが無い', rec('2026-12-01', ['レモンボトル6回'], redeemed=['レモンボトル6回']), True),
    ('幹細胞コースの消化に幹細胞が無い', rec('2026-12-01', ['幹細胞６回', '幹細胞パック'], redeemed=['幹細胞６回']), True),
    ('幹細胞コースの消化＋両方', rec('2026-12-01', ['幹細胞６回', '幹細胞', '幹細胞パック'], redeemed=['幹細胞６回']), False),
    ('全身痩身だけ（関係なし）', rec('2026-12-01', ['全身12回'], redeemed=['全身12回']), False),
]


def main():
    bad = 0
    for desc, r, expect in CASES:
        found, _ = c.analyze({'records': [r]}, TODAY)
        ok = bool(found) == expect
        bad += not ok
        print(('OK ' if ok else 'NG ') + desc + ('' if ok else f' → {[f["log"] for f in found]}'))
    # 直近2日の売上削除
    hist = {'history': {'幹細胞': [{'occurredAt': '2026-12-08T10:00:00', 'delta': 1, 'moveType': 'return', 'content': '売上削除'}]}}
    found, _ = c.analyze(hist, TODAY)
    ok = len(found) == 1
    bad += not ok
    print(('OK ' if ok else 'NG ') + '直近2日の売上削除')
    print(f'{"✅ 判定テスト 全部一致" if not bad else f"🚨 判定テスト 食い違い {bad}件"}（{len(CASES) + 1}通り）')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
