#!/usr/bin/env python3
"""タイムカードの「日報メモ」の日に、日当¥5,000が残っていないかを見比べる（2026-12-12 彩さん OK）。

事故（2026-12-11 判明）：メモの日は日当なし、という決まりがタイムカード側で一度も効いておらず（日付の型の食い違い）、
10/9 に¥5,000が付いたまま11月の明細まで誰も気づかなかった。この点検が毎晩動けば、メモを書いた翌日には🚨が来る。

使い方：
  python3 timecard_check.py                 今月と先月を見る。残っていれば timecard_alert.txt に本文を書く（終了コードは0）
  python3 timecard_check.py --month 2026-11 その月だけ見る
  python3 timecard_check.py --strict        残っていれば終了コード1（明細を作る前に止める用）
正常なら「✅ タイムカード OK」だけ出て、何も書かない。
"""
import datetime
import sys
import urllib.error

import salary_slip as ss

STAFF = ['中田有加']
ALERT = 'timecard_alert.txt'


def month_sheet(staff, month, at):
    """その月のタイムカードの行（日付・出勤・退勤・日当）。シートが無い月（打刻なし）は空"""
    try:
        return ss.sheet_values(ss.TIMECARD_ID, f"'{staff}_{month}'!A1:D40", at)[1:]
    except urllib.error.HTTPError as e:
        if e.code == 400:
            return []
        raise


def leftover(rows, memo):
    """メモの日なのに日当の金額が残っている行 → [(日付, 金額)]"""
    out = []
    for r in rows:
        r = (list(r) + [''] * 4)[:4]
        d = str(r[0])[:10]
        amt = int(''.join(ch for ch in str(r[3]) if ch.isdigit()) or 0)
        if d and d in memo and amt:
            out.append((d, amt))
    return out


def months_to_check(today=None):
    today = today or datetime.date.today()
    first = today.replace(day=1)
    prev = (first - datetime.timedelta(days=1)).strftime('%Y-%m')
    return [today.strftime('%Y-%m'), prev]


def check(months, at=None):
    at = at or ss.gtoken()
    probs = []
    for month in months:
        for staff in STAFF:
            memo = ss.memo_days(staff, month, at)
            for d, amt in leftover(month_sheet(staff, month, at), memo):
                probs.append(f'{staff} {d} の日当 ¥{amt:,} がメモの日に残っています')
    return probs


def main():
    args = sys.argv[1:]
    strict = '--strict' in args
    months = [args[args.index('--month') + 1]] if '--month' in args else months_to_check()
    probs = check(months)
    if probs:
        body = '\n'.join(probs) + '\n\nタイムカードの日当は、メモがある日は空欄になる決まりです。タイムカードを開いて確かめてください。'
        print('🚨 タイムカードのメモの日に日当が残っています:')
        for p in probs:
            print(' -', p)
        open(ALERT, 'w', encoding='utf-8').write(body)
        return 1 if strict else 0
    print(f'✅ タイムカード OK（{"・".join(months)} のメモの日に日当は残っていない）')
    return 0


if __name__ == '__main__':
    sys.exit(main())
