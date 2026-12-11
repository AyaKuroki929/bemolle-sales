#!/usr/bin/env python3
"""スタッフの月次報酬明細をPDFで出す。

  python3 salary_slip.py 2026-08 中田有加 [--extra 2026-08-06:1200:プラペン研修2時間（600円×2）]

売上日報のウェブアプリ（getSalary / getIncentive）とタイムカードから材料を取り、
何に対していくら出ているかを1行ずつ並べる。出力は Google ドライブ ＞ Bemolle ＞ スタッフ ＞ 業務委託 ＞ 報酬明細（フォルダIDで固定）。
--extra は、システムにまだ入っていない特別日当を手で足すとき用（無ければ不要）。
--note "文" は出し直す明細に「訂正」の枠を付ける。--suffix "（訂正）" は前の明細を残して別の名前で保存する。
--strike は訂正版＝元の明細の形のまま、メモの日に付いていた日当・日数・合計に赤線を引いて正しい値を横に出す。
「相殺」タブ（売上日報のスプレッドシート：対象月・氏名・金額・内容）の行は、その月の明細の最後に出て合計から引く・足す。
日報メモがある日は、タイムカードに¥5,000が残っていても日当に数えない（2026-12-11 彩さん）。
"""
import json, os, sys, urllib.request, urllib.parse, collections, datetime, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
TIMECARD_ID = '1gXmNha2fizWQsn7Y64kaWhwxitpt-g6mDGfdFGTl2So'


def api_url():
    s = (HERE / 'index.html').read_text(encoding='utf-8')
    return re.search(r"https://script\.google\.com/macros/s/[^']+", s).group(0)


def app(action, **params):
    q = urllib.parse.urlencode(dict(params, action=action, pin=os.environ.get('BEMOLLE_PIN', '')))
    return json.load(urllib.request.urlopen(api_url() + '?' + q))['data']


def gtoken():
    raw = os.environ.get('GOOGLE_TOKEN')
    t = json.loads(raw) if raw else json.load(open(os.path.expanduser('~/.google_drive_token.json')))
    d = urllib.parse.urlencode({'client_id': t['client_id'], 'client_secret': t['client_secret'],
                                'refresh_token': t['refresh_token'], 'grant_type': 'refresh_token'}).encode()
    return json.load(urllib.request.urlopen('https://oauth2.googleapis.com/token', d))['access_token']


def sheet_values(ssid, rng, at):
    u = f'https://sheets.googleapis.com/v4/spreadsheets/{ssid}/values/' + urllib.parse.quote(rng)
    return json.load(urllib.request.urlopen(urllib.request.Request(u, headers={'Authorization': 'Bearer ' + at}))).get('values', [])


def memo_days(staff, month, at):
    """タイムカードの「日報メモ」に、その月・そのスタッフのメモがある日付の集まり（どんなメモでも）"""
    out = set()
    for r in sheet_values(TIMECARD_ID, "'日報メモ'!A2:C1000", at):
        r = (r + [''] * 3)[:3]
        d = str(r[0])[:10]
        if d[:7] == month and str(r[1]) == staff and str(r[2]).strip():
            out.add(d)
    return out


def timecard(staff, month):
    at = gtoken()
    v = sheet_values(TIMECARD_ID, f"'{staff}_{month}'!A1:D40", at)
    # 日報メモがある日は、タイムカードに¥5,000が残っていても日当に数えない（その日の金額は彩さんが特別日当に入れる。
    # 2026-12-11 彩さん「メモがある日は、どんなメモがあっても5000円は付けない」）
    memo = memo_days(staff, month, at)
    out, times, removed = [], {}, []
    for r in v[1:]:
        r = (r + [''] * 4)[:4]
        amt = int(re.sub(r'[^\d]', '', str(r[3])) or 0)
        if not r[0]:
            continue
        if str(r[0])[:10] in memo:
            if amt:   # 前はこの¥5,000を数えていた日。訂正版で赤線を引くために控える（--strike）
                removed.append({'date': str(r[0])[:10], 'in': r[1], 'out': r[2], 'amount': amt})
            amt = 0
        if amt:
            out.append({'date': str(r[0])[:10], 'in': r[1], 'out': r[2], 'amount': amt})
        elif r[1] or r[2]:
            # 日当なしでも打刻がある日（時給の時短勤務など）。特別日当の行に時間を添えるのに使う
            times[str(r[0])[:10]] = (r[1], r[2])
    return out, times, removed


def round5(tin, tout):
    """給料計算の5分単位（開始は切り上げ・終了は切り捨て。2026-10-12 彩さん）"""
    def mins(t):
        m = re.match(r'(\d{1,2}):(\d{2})', str(t))
        return int(m.group(1)) * 60 + int(m.group(2)) if m else None
    a, b = mins(tin), mins(tout)
    if a is None or b is None:
        return ''
    a = -(-a // 5) * 5          # 切り上げ
    b = b // 5 * 5              # 切り捨て
    return f'{a // 60}:{a % 60:02d}〜{b // 60}:{b % 60:02d}'


# 置き場所はフォルダIDで固定（Googleドライブ ＞ Bemolle ＞ スタッフ ＞ 業務委託 ＞ 報酬明細）。名前で探すと同名フォルダが複数ある時に違う方へ入る
# 2026-11-30 彩さんが Bemolle/報酬明細 からここへ移した（「これからはここに保存して」）。旧ID 1AyzOSTECvuGdufRKoU8FdRFAQJCCMiRP
PAYSLIP_FOLDER_ID = '1QzqS9Q7gbcbkkMrkWxQz_bjhfAS04Tmp'

def upload_to_drive(path, folder_name='報酬明細', fid=None):
    """Google ドライブのフォルダ（既定は Bemolle ＞ スタッフ ＞ 業務委託 ＞ 報酬明細）へ置く。同じ名前があれば差し替える"""
    at = gtoken()
    H = {'Authorization': 'Bearer ' + at}
    def j(url, method='GET', body=None, headers=None):
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        h = dict(H); h.update(headers or {})
        if isinstance(body, dict): h['Content-Type'] = 'application/json'
        return json.load(urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=h)))
    fid = fid or PAYSLIP_FOLDER_ID
    chk = j(f'https://www.googleapis.com/drive/v3/files/{fid}?fields=id,name,trashed')
    if chk.get('trashed'):
        raise SystemExit(f'⛔ 置き場のフォルダ（{folder_name}・{fid}）がゴミ箱にある。置き場所を確認してから実行する')
    q2 = urllib.parse.urlencode({'q': f"name='{path.name}' and '{fid}' in parents and trashed=false", 'fields': 'files(id)'})
    old = j('https://www.googleapis.com/drive/v3/files?' + q2).get('files', [])
    boundary = 'xxBOUNDARYxx'
    meta = json.dumps({'name': path.name, **({} if old else {'parents': [fid]})}).encode()
    body = (b'--' + boundary.encode() + b'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n' + meta +
            b'\r\n--' + boundary.encode() + b'\r\nContent-Type: application/pdf\r\n\r\n' + path.read_bytes() +
            b'\r\n--' + boundary.encode() + b'--')
    hdr = {'Content-Type': f'multipart/related; boundary={boundary}'}
    if old:
        r = j(f'https://www.googleapis.com/upload/drive/v3/files/{old[0]["id"]}?uploadType=multipart&fields=id,webViewLink', 'PATCH', body, hdr)
    else:
        r = j('https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,webViewLink', 'POST', body, hdr)
    print(f'Googleドライブ「{folder_name}」に置きました: {r.get("webViewLink", "")}')
    return r


# 税理士（山形さん）との共有フォルダにも写しを置く（2026-12-09 彩さん「有加さんの明細も自動保存するようにして
# 7期目にはまた別のフォルダができるので同じルールで」）。
# 置き場＝☆山形さん共有 ＞ ◯期のフォルダ ＞ ④給与明細 ＞ 業務委託スタッフ ＞ ◯月（明細の対象月）。
# 期は9月始まり（6期＝2026年9月〜2027年8月）。期のフォルダは名前の先頭の数字（全角も可）＋「期」で探す。
# 月のフォルダが無ければ作る。期・④給与明細・業務委託スタッフが無ければ止めて🚨（黙って置き損ねない）。
TAX_SHARE_ROOT_ID = '1_XX2vvsMZh7iUoneO72qbo6do7iIRlxv'

def period_of(month):
    y, m = int(month[:4]), int(month[5:7])
    return (y - 2020) if m >= 9 else (y - 2021)

def tax_share_period_child(month, match, label):
    """☆山形さん共有 ＞ その月の期のフォルダ ＞ 名前が match に合う子フォルダ のIDを返す（無い・2つ以上なら止める）"""
    at = gtoken()
    H = {'Authorization': 'Bearer ' + at}
    def children(pid):
        q = urllib.parse.urlencode({'q': f"'{pid}' in parents and trashed=false and mimeType='application/vnd.google-apps.folder'",
                                    'fields': 'files(id,name)', 'pageSize': 200})
        return json.load(urllib.request.urlopen(urllib.request.Request('https://www.googleapis.com/drive/v3/files?' + q, headers=H)))['files']
    n = period_of(month)
    z = str.maketrans('０１２３４５６７８９', '0123456789')
    def is_period(name):
        mm = re.match(r'\s*([0-9０-９]+)期', name)
        return bool(mm) and int(mm.group(1).translate(z)) == n
    ps = [f for f in children(TAX_SHARE_ROOT_ID) if is_period(f['name'])]
    if len(ps) != 1:
        raise SystemExit(f'⛔ 山形さん共有フォルダの「{n}期」が {len(ps)} 個見つかった（1個のはず）。置き場所を確認する')
    cs = [f for f in children(ps[0]['id']) if match(f['name'])]
    if len(cs) != 1:
        raise SystemExit(f'⛔ 「{ps[0]["name"]}」の「{label}」が {len(cs)} 個見つかった（1個のはず）。置き場所を確認する')
    return cs[0]['id'], f'{ps[0]["name"]}/{cs[0]["name"]}'


def tax_share_month_folder(month):
    at = gtoken()
    H = {'Authorization': 'Bearer ' + at}
    def children(pid):
        q = urllib.parse.urlencode({'q': f"'{pid}' in parents and trashed=false and mimeType='application/vnd.google-apps.folder'",
                                    'fields': 'files(id,name)', 'pageSize': 200})
        return json.load(urllib.request.urlopen(urllib.request.Request('https://www.googleapis.com/drive/v3/files?' + q, headers=H)))['files']
    def one(pid, pred, label):
        hit = [f for f in children(pid) if pred(f['name'])]
        if len(hit) != 1:
            raise SystemExit(f'⛔ 山形さん共有フォルダの「{label}」が {len(hit)} 個見つかった（1個のはず）。置き場所を確認する')
        return hit[0]['id']
    n = period_of(month)
    z = str.maketrans('０１２３４５６７８９', '0123456789')
    def is_period(name):
        mm = re.match(r'\s*([0-9０-９]+)期', name)
        return bool(mm) and int(mm.group(1).translate(z)) == n
    pid = one(TAX_SHARE_ROOT_ID, is_period, f'{n}期')
    kid = one(pid, lambda x: '給与明細' in x, f'{n}期の④給与明細')
    sid = one(kid, lambda x: x.strip() == '業務委託スタッフ', '業務委託スタッフ')
    mname = f'{int(month[5:7])}月'
    hit = [f for f in children(sid) if f['name'].strip() == mname]
    if len(hit) > 1:
        raise SystemExit(f'⛔ 業務委託スタッフの「{mname}」が {len(hit)} 個ある。置き場所を確認する')
    if hit:
        return hit[0]['id'], f'{n}期/④給与明細/業務委託スタッフ/{mname}'
    body = json.dumps({'name': mname, 'mimeType': 'application/vnd.google-apps.folder', 'parents': [sid]}).encode()
    r = json.load(urllib.request.urlopen(urllib.request.Request('https://www.googleapis.com/drive/v3/files?fields=id',
                  data=body, method='POST', headers=dict(H, **{'Content-Type': 'application/json'}))))
    return r['id'], f'{n}期/④給与明細/業務委託スタッフ/{mname}（作成）'


def yen(n):
    return f'¥{int(n):,}'


def md(d):
    return f'{int(d[5:7])}/{int(d[8:10])}'


def kind_of(label):
    if '物販10%' in label: return '物販'
    if '定期便' in label: return '定期便'
    if '%）' in label: return '契約'
    return '施術'


def build_html(staff, month, sal, inc, tc, extras, adjusts=(), correction='', removed=(), strike=False):
    y, m = month.split('-')
    detail = sorted(inc['detail'], key=lambda d: (d['date'], kind_of(d['label'])))
    by_day = collections.OrderedDict()
    for d in detail:
        by_day.setdefault(d['date'], []).append(d)

    # 施術の件数（種類別）
    treat_cnt = collections.Counter()
    for d in detail:
        if kind_of(d['label']) == '施術' and d['amount'] > 0:
            k = d['label'].split('（')[0]
            treat_cnt[k] += 1

    daily_total = sum(t['amount'] for t in tc)
    extra_total = sum(e['amount'] for e in extras)
    adjust_total = sum(a['amount'] for a in adjusts)
    grand = daily_total + extra_total + inc['total'] + adjust_total

    rows = []
    for day, ds in by_day.items():
        sub = sum(d['amount'] for d in ds)
        rows.append(f'<tr class="day"><td colspan="4">{md(day)}</td><td class="n">{yen(sub)}</td></tr>')
        for d in ds:
            k = kind_of(d['label'])
            # 「内容」は品名＋（計算の根拠）。品名が根拠に含まれていれば根拠だけにして重ならないようにする
            name, label = d.get('name', ''), d['label']
            note = label if label.startswith(name) else f'{name}　{label}'
            if k == '施術':
                note = f'{name}<span class="mini">　{label}</span>'
            elif '（' in note:
                head, tail = note.split('（', 1)
                note = f'{head}<span class="mini">（{tail}</span>'
            cust = d.get('customer', '')
            rows.append(f'<tr><td></td><td class="k {k}">{k}</td><td>{cust + " 様" if cust else ""}</td>'
                        f'<td>{note}</td>'
                        f'<td class="n">{yen(d["amount"]) if d["amount"] else "—"}</td></tr>')
    # 訂正版（--strike）＝元の明細の形のまま、間違っていた所に赤線を引き、正しい値を横に出す
    # （2026-12-11 彩さん「元々の明細に、訂正箇所だけ赤線でばつとかしてわかるように載せて欲しい」）
    strike = strike and bool(removed)
    removed_total = sum(t['amount'] for t in removed)
    if strike:
        allrows = sorted(list(tc) + [dict(t, _x=True) for t in removed], key=lambda t: t['date'])
        tc_rows = ''.join(
            (f'<tr class="x"><td>{md(t["date"])}</td><td>{t["in"]}〜{t["out"]}</td><td class="n">{yen(t["amount"])}</td></tr>'
             if t.get('_x') else
             f'<tr><td>{md(t["date"])}</td><td>{t["in"]}〜{t["out"]}</td><td class="n">{yen(t["amount"])}</td></tr>') for t in allrows)
        daily_label = (f'日当（出勤 <s class="x">{len(tc) + len(removed)}日</s> {len(tc)}日 × ¥5,000）')
        daily_cell = f'<s class="x">{yen(daily_total + removed_total)}</s> {yen(daily_total)}'
        grand_cell = f'<s class="x">{yen(grand + removed_total)}</s> {yen(grand)}'
    else:
        tc_rows = ''.join(f'<tr><td>{md(t["date"])}</td><td>{t["in"]}〜{t["out"]}</td><td class="n">{yen(t["amount"])}</td></tr>' for t in tc)
        daily_label = f'日当（出勤 {len(tc)}日 × ¥5,000）'
        daily_cell = yen(daily_total)
        grand_cell = yen(grand)
    ex_rows = ''.join(f'<tr><td>{md(e["date"])}</td><td>{e["memo"]}</td><td class="n">{yen(e["amount"])}</td></tr>' for e in extras)
    # 相殺＝前の月の明細の間違いを、この月の最後で精算する（マイナスは引く）。「相殺」タブの行がそのまま出る
    adj_rows = ''.join(f'<tr><td>{a["memo"]}</td><td class="n">{yen(a["amount"])}</td></tr>' for a in adjusts)
    adj_html = (f'<h2>相殺（前の月の精算）</h2><table><tr><th>内容</th><th class="n">金額</th></tr>{adj_rows}'
                f'<tr class="total"><td>相殺 合計</td><td class="n">{yen(adjust_total)}</td></tr></table>') if adjusts else ''
    # 訂正＝出し直した明細に、どこが違っていたかを枠で書く（--note）。⚠️上の行の「note」（内容の列）と別の名前にする（同じ名前で上書きされ、枠に品名が出た。2026-12-11）
    note_html = f'<h2>訂正</h2><div class="note">{correction}</div>' if correction else ''
    today = datetime.date.today().strftime('%Y年%-m月%-d日')

    return f"""<!doctype html><html lang="ja"><head><meta charset="utf-8">
<style>
@page{{size:A4;margin:16mm 14mm}}
body{{font-family:"Hiragino Sans","Hiragino Kaku Gothic ProN","Noto Sans CJK JP","Noto Sans JP",sans-serif;color:#2b2b2b;font-size:11.5px;line-height:1.5}}
h1{{font-size:18px;margin:0 0 2px}} .sub{{color:#777;font-size:11px;margin-bottom:14px}}
h2{{font-size:13px;margin:16px 0 6px;padding-left:8px;border-left:4px solid #b07a80}}
table{{width:100%;border-collapse:collapse}} th,td{{padding:4px 6px;border-bottom:1px solid #e4dcd6;vertical-align:top}}
th{{text-align:left;font-weight:600;color:#7a6a64;font-size:10.5px;background:#faf6f3}}
td.n,th.n{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}
tr.day td{{background:#f6efe9;font-weight:700;border-bottom:1px solid #d9cfc8}}
.k{{font-size:10px;color:#fff;border-radius:3px;padding:1px 6px;white-space:nowrap}}
.施術{{background:#5b8c6e}} .契約{{background:#b99a66}} .物販{{background:#b07a80}} .定期便{{background:#7e93b8}}
.mini{{color:#888;font-size:10px}}
.total td{{font-size:14px;font-weight:700;background:#f6efe9;border-top:2px solid #b07a80}}
.box{{display:flex;gap:12px}} .box>div{{flex:1}}
s.x{{color:#c0392b;text-decoration:line-through;text-decoration-color:#c0392b;text-decoration-thickness:2px;margin-right:6px;font-weight:400}}
tr.x td{{color:#c0392b;text-decoration:line-through;text-decoration-color:#c0392b;text-decoration-thickness:2px}}
.note{{border:1px solid #b07a80;background:#fff7f5;border-radius:6px;padding:8px 12px;white-space:pre-wrap;line-height:1.7}}
</style></head><body>
<h1>報酬明細　{y}年{int(m)}月分</h1>
<div class="sub">{staff} 様　／　株式会社紫妃彩　Beauty Salon Bemolle　／　発行日 {today}</div>

<h2>合計</h2>
<table>
<tr><td>{daily_label}</td><td class="n">{daily_cell}</td></tr>
{''.join(f'<tr><td>特別日当（{md(e["date"])} {e["memo"]}）</td><td class="n">{yen(e["amount"])}</td></tr>' for e in extras)}
<tr><td>インセンティブ</td><td class="n">{yen(inc['total'])}</td></tr>
{''.join(f'<tr><td>相殺（{a["memo"]}）</td><td class="n">{yen(a["amount"])}</td></tr>' for a in adjusts)}
<tr class="total"><td>お支払い合計</td><td class="n">{grand_cell}</td></tr>
</table>
{note_html}

<h2>インセンティブの内訳</h2>
<div class="box">
<div><table>
<tr><th>区分</th><th class="n">金額</th></tr>
<tr><td>施術（件数 × 単価）</td><td class="n">{yen(inc['treat'])}</td></tr>
<tr><td>契約（月内の件数で 5%→8%→10%）</td><td class="n">{yen(inc['contract'])}</td></tr>
<tr><td>物販（10%）</td><td class="n">{yen(inc['product'])}</td></tr>
<tr><td>定期便（5%）</td><td class="n">{yen(inc['subscribe'])}</td></tr>
<tr class="total"><td>合計</td><td class="n">{yen(inc['total'])}</td></tr>
</table></div>
<div><table>
<tr><th>施術の件数</th><th class="n">件</th><th class="n">単価</th></tr>
{''.join(f'<tr><td>{k}</td><td class="n">{v}</td><td class="n">{yen({"全身":3000,"半身":2250,"セルマン":2250,"プラペン":1800,"部位":500}.get(k,0))}</td></tr>' for k,v in treat_cnt.most_common())}
</table></div>
</div>

<h2>日ごとの明細</h2>
<table>
<tr><th style="width:44px">日付</th><th style="width:52px">区分</th><th style="width:90px">お客様</th><th>内容</th><th class="n">金額</th></tr>
{''.join(rows)}
</table>

<div class="box" style="margin-top:14px">
<div><h2>出勤（日当）</h2><table><tr><th>日付</th><th>時間</th><th class="n">日当</th></tr>{tc_rows}</table></div>
<div>{'<h2>特別日当</h2><table><tr><th>日付</th><th>内容</th><th class="n">金額</th></tr>'+ex_rows+'</table>' if extras else ''}</div>
</div>
{adj_html}
</body></html>"""


def opt(name, default=''):
    """--name 値 の形の引数（値は1つ）"""
    if name in sys.argv and sys.argv.index(name) + 1 < len(sys.argv):
        return sys.argv[sys.argv.index(name) + 1]
    return default


def main():
    skip = {opt('--note'), opt('--suffix')} - {''}
    args = [a for a in sys.argv[1:] if not a.startswith('--') and a not in skip]
    month = args[0] if args else datetime.date.today().strftime('%Y-%m')
    staff = args[1] if len(args) > 1 else '中田有加'
    note = opt('--note')        # 訂正の但し書き（出し直す時）
    strike = '--strike' in sys.argv   # 訂正版＝元の形のまま、間違っていた所に赤線（メモの日に付いていた日当）
    suffix = opt('--suffix')    # ファイル名の末尾（例「（訂正）」＝前の明細を残して別の名前で保存）
    extras = []
    if '--extra' in sys.argv:
        for spec in sys.argv[sys.argv.index('--extra') + 1:]:
            if spec.startswith('--'): break
            d, a, memo = spec.split(':', 2)
            extras.append({'date': d, 'amount': int(a), 'memo': memo})

    sal = app('getSalary', month=month)
    inc = [x for x in app('getIncentive', month=month)['staff'] if x['staff'] == staff][0]
    # システムに入っている特別日当
    for a in sal.get('allowances', []):
        if a.get('staff') == staff:
            extras.append({'date': a['date'], 'amount': int(a['amount']), 'memo': a.get('memo') or a.get('reason', '')})
    adjusts = [a for a in sal.get('adjustments', []) if a.get('staff') == staff]
    tc, tc_times, removed = timecard(staff, month)
    # タイムカードに打刻がある特別日当の日は、5分単位に丸めた時間を内容へ添える
    # （打刻が無い日＝研修などはそのまま。2026-10-12 彩さん）
    for e in extras:
        t = tc_times.get(e['date'])
        if t:
            span = round5(t[0], t[1])
            if span and span not in e['memo']:
                e['memo'] = (e['memo'] + ' ' if e['memo'] else '') + f'（{span}）'

    html = build_html(staff, month, sal, inc, tc, extras, adjusts, note, removed, strike)
    # 置き場所は Google ドライブの「報酬明細」フォルダ（PCを閉じていても毎月1日に自動で作るため。
    # 2026-09-21 彩さん「10月1日に作ってOK　PC閉じてても作る？」）。
    # 2026-10-13 iCloud をやめて Google ドライブに一本化（彩さん「全てGoogleドライブに引っ越す」）。
    # PDFは作業用に out/ に作り、置き場所は upload_to_drive の Google ドライブ ＞ Bemolle ＞ スタッフ ＞ 業務委託 ＞ 報酬明細 だけ
    out_dir = Path('out')
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f'{staff}_{month[:4]}年{int(month[5:])}月_報酬明細{suffix}.pdf'
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page()
        pg.set_content(html, wait_until='load')
        pg.pdf(path=str(out), format='A4', print_background=True)
        b.close()
    total = sum(t['amount'] for t in tc) + sum(e['amount'] for e in extras) + inc['total'] + sum(a['amount'] for a in adjusts)
    # ① 自己検算：できたPDFの文字を読み直し、計算した値と突き合わせる。合わなければドライブに置かずに止める
    # （止まると毎月1日の自動実行は🚨のLINEになる。2026-12-11 訂正の枠に品名が出た明細を見ずに渡した→彩さん「この再発防止は？」）
    import slip_check
    probs = slip_check.check_pdf(out, {
        'staff': staff, 'title': f'報酬明細 {month[:4]}年{int(month[5:])}月分', 'grand': total, 'days': len(tc),
        'days_old': (len(tc) + len(removed)) if (strike and removed) else None,
        'adjust_total': sum(a['amount'] for a in adjusts), 'correction': note})
    if probs:
        print('🚨 明細の検算が合わない（Googleドライブには置かない）:')
        for x in probs:
            print(' -', x)
        sys.exit(1)
    print(f'✅ 明細 検算 OK（出勤 {len(tc)}日・お支払い合計 {total:,}円・PDFの文字と一致）')
    print(f'作成: {out}')
    upload_to_drive(out)
    sfid, slabel = tax_share_month_folder(month)
    upload_to_drive(out, folder_name='山形さん共有 ' + slabel, fid=sfid)
    print(f'  日当 {sum(t["amount"] for t in tc):,} + 特別日当 {sum(e["amount"] for e in extras):,} '
          f'+ インセンティブ {inc["total"]:,} + 相殺 {sum(a["amount"] for a in adjusts):,} = {total:,}円（明細 {len(inc["detail"])}行）')


if __name__ == '__main__':
    main()
