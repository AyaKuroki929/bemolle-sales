#!/usr/bin/env python3
"""timecard_check.py の点検の点検。作り物のデータ（テスト_）で、残っている時に🚨・無い時に黙るかを確かめる。
実行: python3 test_timecard_check.py（通れば「✅ タイムカード点検の試し運転 OK」）"""
import datetime
import os
import sys
import urllib.error

import salary_slip as ss
import timecard_check as tc

tc.STAFF = ['テスト_スタッフ']
MEMO = [['2026-11-09', 'テスト_スタッフ', '時給'], ['2026-11-20', 'テスト_スタッフ', 'アフター30分'], ['2026-11-25', '別の人', 'x'], ['2026-11-26', 'テスト_スタッフ', '']]
SHEET = {}


def fake_values(ssid, rng, at):
    if '日報メモ' in rng:
        return MEMO
    key = rng.split("'")[1]
    if key not in SHEET:
        raise urllib.error.HTTPError('u', 400, 'no sheet', {}, None)
    return [['日付', '出勤', '退勤', '日当']] + SHEET[key]


ss.sheet_values = fake_values
fails = []


def case(name, sheet, months, expect):
    SHEET.clear(); SHEET.update(sheet)
    got = tc.check(months, at='x')
    ok = (len(got) == expect) if isinstance(expect, int) else all(e in ' '.join(got) for e in expect)
    print(('OK ' if ok else 'NG ') + name, got if not ok else '')
    if not ok:
        fails.append(name)


rows = lambda *r: [list(x) for x in r]
# 1 メモの日（時給）に¥5,000が残っている＝事故の形 → 🚨1件
case('メモの日に¥5,000が残る', {'テスト_スタッフ_2026-11': rows(['2026-11-08', '10:00', '19:00', '¥5,000'], ['2026-11-09', '14:26', '18:43', '¥5,000'])}, ['2026-11'], ['2026-11-09', '5,000'])
# 2 メモの日が空欄 → 黙る
case('メモの日は空欄', {'テスト_スタッフ_2026-11': rows(['2026-11-08', '10:00', '19:00', '¥5,000'], ['2026-11-09', '14:26', '18:43', ''])}, ['2026-11'], 0)
# 3 どんなメモでも（アフター30分）残っていれば🚨
case('アフターのメモの日も', {'テスト_スタッフ_2026-11': rows(['2026-11-20', '10:00', '19:00', '5000'])}, ['2026-11'], ['2026-11-20'])
# 4 別の人のメモ・空のメモの日は数えない
case('別の人・空メモは対象外', {'テスト_スタッフ_2026-11': rows(['2026-11-25', '10:00', '19:00', '¥5,000'], ['2026-11-26', '10:00', '19:00', '¥5,000'])}, ['2026-11'], 0)
# 5 打刻の無い月（シートが無い） → 黙る
case('シートが無い月', {}, ['2026-10'], 0)
# 6 2か月分で、片方だけ残る → 1件
case('今月と先月で1件', {'テスト_スタッフ_2026-11': rows(['2026-11-09', '14:26', '18:43', '¥5,000']), 'テスト_スタッフ_2026-12': rows(['2026-12-01', '10:00', '19:00', '¥5,000'])}, ['2026-12', '2026-11'], 1)
# 7 見る月の決め方：12/12なら 2026-12 と 2026-11、1/3 なら 2027-01 と 2026-12
m1 = tc.months_to_check(datetime.date(2026, 12, 12)); m2 = tc.months_to_check(datetime.date(2027, 1, 3))
print(('OK ' if (m1, m2) == (['2026-12', '2026-11'], ['2027-01', '2026-12']) else 'NG ') + '見る月', m1, m2)
if (m1, m2) != (['2026-12', '2026-11'], ['2027-01', '2026-12']):
    fails.append('見る月')
if fails:
    print('🚨 タイムカード点検の試し運転が落ちた:', fails); sys.exit(1)
print('✅ タイムカード点検の試し運転 OK（7通り）')
