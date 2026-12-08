#!/usr/bin/env python3
"""幹細胞と幹細胞パックの在庫がずれる入力を、その日のうちに見つける（毎晩の取り込みの後に走る）。

2026-12-08 彩さん「今日数を合わせたので、ずれが今後起きないように対策を」。
同日に分かったずれの正体＝10/31の松田さんの売上を11/19に直したとき、幹細胞パックが消えたまま
になっていた（幹細胞の施術は必ず「幹細胞1＋パック1」の組なのに、幹細胞だけになっていた）。
システムの足し引きは合っていたので、見つけるには「売上の中身の組」を見るしかない。

見るもの（うらかたさんは読むだけ・書き換えない）
  A. 売上の組の崩れ（今月＋先月の全会計を、来店日×お客様でまとめて見る）
     ・プラペン幹細胞体験／幹細胞コースの消化 → 幹細胞1以上 と 幹細胞パック1以上 の両方が要る
     ・幹細胞があるのにパックが無い
     ・プラペン体験（幹細胞なし）なのにパックが無い
  B. 直近2日の在庫調整（クイック編集・手動更新）でメモが空
  C. 直近2日の売上削除（消した分の幹細胞・パックを入れ直したかの確認）
  D. 今の在庫数（記録用。LINEには出さない）

同じ崩れを毎晩知らせないよう、知らせた分の印（名前を含まない hash）を stock_state/seen.json に
残す（GitHub Actions では actions/cache で持ち越す）。新しい崩れが出たときだけ 🚨 を出す。

使い方
  python3 check_stock_pairs.py            … うらかたさんにログインして調べる（URAKATA_EMAIL/PASSWORD）
  python3 check_stock_pairs.py --json f   … 取ってきた中身（JSON）だけで判定する（手元の確認用）
終わり方
  崩れが新しく見つかれば stock_alert.txt に本文を書いて exit 2（ワークフローがLINEで知らせる）
  見つからなければ exit 0
⚠️ このリポジトリは公開。標準出力にはお客様の名前を出さない（名字の1文字目＋○）。名前は stock_alert.txt だけ。
"""
import os, sys, json, hashlib, datetime as dt

BASE = 'https://urakatasan.jp'
KAN, PACK = '幹細胞', '幹細胞パック'
STATE = os.path.join('stock_state', 'seen.json')
ALERT = 'stock_alert.txt'


def mask(name):
    name = (name or '').strip()
    return (name[0] + '○') if name else '（名前なし）'


def analyze(data, today=None):
    """data = {records:[会計...], history:{幹細胞:[...], 幹細胞パック:[...]}, stock:{幹細胞:n, 幹細胞パック:n}}
    戻り = (崩れの一覧[{key, log, line}], 記録用の行[])"""
    today = today or dt.date.today()
    since = (today - dt.timedelta(days=2)).isoformat()
    found, notes = [], []

    # A. 来店日×お客様でまとめる（同じ日に会計が2件に分かれていることがある。10/27 中井さん）
    groups = {}
    for r in data.get('records', []):
        key = (str(r.get('date', '')), str(r.get('customer') or '').strip())
        groups.setdefault(key, []).extend(r.get('lineItems') or [])
    for (d, cust), lines in sorted(groups.items()):
        kan = sum(int(l.get('quantity') or 0) for l in lines if l.get('name') == KAN)
        pack = sum(int(l.get('quantity') or 0) for l in lines if l.get('name') == PACK)
        needs_both = any(l.get('name') == 'プラペン幹細胞体験' for l in lines) or any(
            l.get('isCourseRedemption') and str(l.get('name', '')).startswith('幹細胞') for l in lines)
        pack_only = any(l.get('name') == 'プラペン体験' for l in lines)
        why = None
        if needs_both and (kan < 1 or pack < 1):
            why = f'幹細胞の施術なのに、{"幹細胞" if kan < 1 else ""}{"と" if kan < 1 and pack < 1 else ""}{"パック" if pack < 1 else ""}が入っていません'
        elif kan >= 1 and pack < 1:
            why = '幹細胞があるのにパックが入っていません'
        elif pack_only and not needs_both and kan < 1 and pack < 1:
            why = 'プラペン体験なのにパックが入っていません'
        if why:
            found.append({'key': f'A|{d}|{cust}|{why}',
                          'log': f'A {d} {mask(cust)}：{why}',
                          'line': f'・{d} {cust}様：{why}（幹細胞{kan}・パック{pack}）'})

    # B・C. 直近2日の在庫調整と売上削除
    for item, recs in (data.get('history') or {}).items():
        for x in recs:
            at = str(x.get('occurredAt', ''))
            if at[:10] < since:
                continue
            mt = x.get('moveType')
            if mt == 'sale':
                continue
            delta = x.get('delta')
            if mt == 'return' or '削除' in str(x.get('content', '')):
                found.append({'key': f'C|{item}|{at}|{delta}',
                              'log': f'C {at} {item} 売上削除 {delta:+}',
                              'line': f'・{at} {item}の売上が消されています（{delta:+}）。消した分の幹細胞とパックを入れ直したか見てください'})
            elif not str(x.get('memo') or '').strip():
                found.append({'key': f'B|{item}|{at}|{delta}',
                              'log': f'B {at} {item} 調整 {delta:+} メモなし',
                              'line': f'・{at} {item}を{delta:+}調整していますが、メモが空です（納品・棚卸し・使用など理由を入れてください）'})

    # D. 今の在庫（記録用）
    for item, n in (data.get('stock') or {}).items():
        notes.append(f'{item} 在庫 {n}')
    return found, notes


def load_seen():
    try:
        return set(json.load(open(STATE, encoding='utf-8')))
    except Exception:
        return set()


def save_seen(seen):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    json.dump(sorted(seen), open(STATE, 'w', encoding='utf-8'))


def hkey(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()[:24]


def collect_with_playwright():
    from playwright.sync_api import sync_playwright
    import fetch_urakata as fu
    today = dt.date.today()
    this_m = today.strftime('%Y-%m')
    prev_m = (today.replace(day=1) - dt.timedelta(days=1)).strftime('%Y-%m')
    out = {'records': [], 'history': {}, 'stock': {}}
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        fu.login(page)
        items = {}
        for ym in (this_m, prev_m):
            d = fu.loader_data(page, f'/dashboard/income?period=month&date={ym}', 'routes/dashboard/income')
            out['records'].extend(d.get('records') or [])
            for it in d.get('items') or []:
                if it.get('name') in (KAN, PACK) and it.get('kind') == 'product':
                    items[it['name']] = it
        for name, it in items.items():
            out['stock'][name] = it.get('stock')
            recs = page.evaluate("""async (id) => {
                const r = await fetch(`/api/dashboard/history?type=item&id=${id}&page=1&attempt=0`, {credentials:'include'});
                const j = await r.json(); return j.records || []; }""", it['id'])
            out['history'][name] = recs
        b.close()
    if set(items) != {KAN, PACK}:
        sys.exit(f'商品が見つかりません: {sorted(items)}')
    return out


def main():
    if '--json' in sys.argv:
        data = json.load(open(sys.argv[sys.argv.index('--json') + 1], encoding='utf-8'))
    else:
        data = collect_with_playwright()
    found, notes = analyze(data)
    print('在庫の見張り（幹細胞・幹細胞パック）：' + '・'.join(notes))
    seen = load_seen()
    new = [f for f in found if hkey(f['key']) not in seen]
    for f in found:
        print(('  新 ' if f in new else '  済 ') + f['log'])
    if not found:
        print('  崩れなし')
    if '--json' not in sys.argv or '--save' in sys.argv:
        save_seen(seen | {hkey(f['key']) for f in found})
    if new:
        body = ['幹細胞・幹細胞パックの入力に、在庫がずれる形のものがあります。うらかたさんで直してください。', ''] + \
               [f['line'] for f in new] + ['', '見る場所：売上管理 → その日の会計／商品管理 → 在庫履歴']
        open(ALERT, 'w', encoding='utf-8').write('\n'.join(body))
        print(f'🚨 新しい崩れ {len(new)}件 → {ALERT}')
        sys.exit(2)
    print('✅ 新しい崩れなし')


if __name__ == '__main__':
    main()
