#!/usr/bin/env python3
"""報酬明細のPDFを読み直して検算する（2026-12-11 彩さん「この再発防止は？」→「はい」）。

事故：訂正の枠に品名「幹細胞パック（物販10%）」が出た明細を、PDFを見ないまま渡した。
対策：
  ① salary_slip.py が PDF を作った直後に、この検算を通す。合わなければ Google ドライブに置かずに止める
     （毎月1日の自動実行では、止まると🚨のLINEが彩さんに届く）
  ③ 私が明細を彩さんに渡す前の関門（台帳 must_see.json の salary_slip_check）：
       python3 slip_check.py <PDF>          … 検算＋1ページ目を画像にして、その場所を出す（Read で開いて見る）
       python3 slip_check.py <PDF> --seen   … 画像を開いた後に。開いた記録（アクセス時刻）があれば「✅ 明細 OK」
     「✅ 明細 OK」が出ていないと、返信を締められない。

検算の中身（PDFの文字から読む）：
  ・「合計」の表の各行の金額を足すと「お支払い合計」になる
  ・日当 ＝ 出勤の日数 × ¥5,000。「出勤（日当）」の表の行数・金額の合計が日当と合う（訂正版は赤線の分も含めて）
  ・「相殺」の行が合計にあれば末尾の「相殺（前の月の精算）」の表もあり、金額が合う（無ければ無い）
  ・「訂正」の枠は、--note を付けた時だけ出て、中身が --note の文そのもの（品名などが出ていない）
  ・スタッフ名と「報酬明細 YYYY年M月分」が出ている
"""
import json, os, re, subprocess, sys, time, unicodedata
from pathlib import Path

STATE = Path(os.path.expanduser('~/.claude/state/slip_check.json'))
YEN = r'¥(-?[\d,]+)'


def pdf_text(path):
    import pypdf
    r = pypdf.PdfReader(str(path))
    t = '\n'.join(p.extract_text() or '' for p in r.pages)
    # Hiragino の PDF は「日」が康熙部首（⽇ U+2F4F）で出る。その範囲だけ普通の漢字に戻す（全体に NFKC をかけると「（」が「(」になる）
    t = ''.join(unicodedata.normalize('NFKC', c) if '\u2f00' <= c <= '\u2fdf' else c for c in t)
    t = t.replace('\u2003', ' ').replace('\u3000', ' ')
    return [re.sub(r'\s+', ' ', l).strip() for l in t.splitlines()]


def _yen(s):
    return int(s.replace(',', ''))


def parse(lines):
    """PDFの行から、検算に使う数字を拾う"""
    p = {'title': '', 'staff_line': '', 'daily_old': None, 'daily': None, 'days_old': None, 'days': None, 'unit': 5000,
         'total_rows': [], 'grand': None, 'adjust_rows': [], 'adjust_total': None, 'has_adjust_section': False,
         'correction': None, 'work_rows': [], 'problems': []}
    if not lines:
        p['problems'].append('PDFから文字が読めない'); return p
    p['title'] = lines[0]
    p['staff_line'] = lines[1] if len(lines) > 1 else ''
    try:
        i0 = lines.index('合計')
    except ValueError:
        p['problems'].append('「合計」の見出しが無い'); return p
    i1 = next((i for i in range(i0, len(lines)) if lines[i].startswith('お支払い合計')), None)
    if i1 is None:
        p['problems'].append('「お支払い合計」の行が無い'); return p
    m = re.search(YEN + r'\s*$', lines[i1])
    p['grand'] = _yen(m.group(1)) if m else None
    # 合計の表：金額で終わる行が1つの項目（長い内容が折り返しても、金額は最後の行にだけ出る）
    for l in lines[i0 + 1:i1]:
        m = re.search(YEN + r'\s*$', l)
        if not m:
            continue
        p['total_rows'].append(_yen(m.group(1)))
        if l.startswith('日当（出勤'):
            d = re.search(r'日当（出勤 (?:(\d+)日 )?(\d+)日 × ¥([\d,]+)）\s*(?:' + YEN + r'\s+)?' + YEN + r'\s*$', l)
            if d:
                p['days_old'] = int(d.group(1)) if d.group(1) else None
                p['days'] = int(d.group(2))
                p['unit'] = _yen(d.group(3))
                p['daily_old'] = _yen(d.group(4)) if d.group(4) else None
                p['daily'] = _yen(d.group(5))
            else:
                p['problems'].append(f'日当の行の形が読めない: {l}')
        if l.startswith('相殺（'):
            p['adjust_rows'].append(_yen(m.group(1)))
    # 訂正の枠：合計の表の直後、「インセンティブの内訳」の前。見出し「訂正」が1行で出る
    i2 = next((i for i in range(i1, len(lines)) if lines[i] == 'インセンティブの内訳'), len(lines))
    seg = lines[i1 + 1:i2]
    if seg and seg[0] == '訂正':
        p['correction'] = '\n'.join(x for x in seg[1:] if x)
    elif seg:
        p['problems'].append(f'合計の表と内訳の間に覚えのない行: {seg[:2]}')
    # 出勤（日当）の表：「10/21 9:07〜18:41 ¥5,000」の形の行
    for l in lines[i2:]:
        w = re.fullmatch(r'\d{1,2}/\d{1,2} \d{1,2}:\d{2}〜\d{1,2}:\d{2} ' + YEN, l)
        if w:
            p['work_rows'].append(_yen(w.group(1)))
    p['has_adjust_section'] = '相殺（前の月の精算）' in lines[i2:]
    for l in lines[i2:]:
        m = re.fullmatch(r'相殺 合計 ' + YEN, l)
        if m:
            p['adjust_total'] = _yen(m.group(1))
    return p


def problems(p, expect=None):
    """合わない所を文で返す（空なら合格）。expect は作った側が知っている値（salary_slip.py から）"""
    out = list(p['problems'])
    if p['grand'] is None:
        return out or ['お支払い合計が読めない']
    if sum(p['total_rows']) != p['grand']:
        out.append(f'合計の表の足し算が合わない: {p["total_rows"]} の合計 {sum(p["total_rows"]):,} ≠ お支払い合計 {p["grand"]:,}')
    if p['days'] is None:
        out.append('日当の行が無い')
    else:
        unit = p['unit']
        if p['daily'] != p['days'] * unit:
            out.append(f'日当 {p["daily"]:,} ≠ {p["days"]}日 × {unit:,}')
        rows_days = p['days_old'] if p['days_old'] is not None else p['days']
        rows_daily = p['daily_old'] if p['daily_old'] is not None else p['daily']
        if len(p['work_rows']) != rows_days:
            out.append(f'出勤の表の行数 {len(p["work_rows"])} ≠ 日当の日数 {rows_days}')
        if sum(p['work_rows']) != rows_daily:
            out.append(f'出勤の表の金額の合計 {sum(p["work_rows"]):,} ≠ 日当 {rows_daily:,}')
        if p['days_old'] is not None and p['daily_old'] != p['days_old'] * unit:
            out.append(f'赤線の日当 {p["daily_old"]:,} ≠ {p["days_old"]}日 × {unit:,}')
    if p['adjust_rows']:
        if not p['has_adjust_section']:
            out.append('合計に相殺があるのに、末尾の「相殺（前の月の精算）」の表が無い')
        elif p['adjust_total'] != sum(p['adjust_rows']):
            out.append(f'相殺 合計 {p["adjust_total"]} ≠ 合計の表の相殺 {sum(p["adjust_rows"])}')
    elif p['has_adjust_section']:
        out.append('合計に相殺が無いのに、末尾に「相殺（前の月の精算）」の表がある')
    if p['correction'] is not None and not p['correction']:
        out.append('「訂正」の枠が空')
    if expect:
        e = expect
        if e.get('staff') and not p['staff_line'].startswith(e['staff'] + ' 様'):
            out.append(f'スタッフ名が違う: {p["staff_line"][:20]}')
        if e.get('title') and p['title'] != e['title']:
            out.append(f'題が違う: {p["title"]} ≠ {e["title"]}')
        if 'grand' in e and p['grand'] != e['grand']:
            out.append(f'お支払い合計 {p["grand"]:,} ≠ 計算した {e["grand"]:,}')
        if 'days' in e and p['days'] != e['days']:
            out.append(f'日当の日数 {p["days"]} ≠ 計算した {e["days"]}')
        if 'days_old' in e and p['days_old'] != e['days_old']:
            out.append(f'赤線の日数 {p["days_old"]} ≠ 計算した {e["days_old"]}')
        if 'adjust_total' in e and (p['adjust_total'] or 0) != e['adjust_total']:
            out.append(f'相殺 {p["adjust_total"]} ≠ 計算した {e["adjust_total"]}')
        if 'correction' in e:
            want = [re.sub(r'\s+', ' ', x).strip() for x in (e['correction'] or '').splitlines() if x.strip()]
            if want and p['correction'] is None:
                out.append('--note を付けたのに「訂正」の枠が無い')
            elif not want and p['correction'] is not None:
                out.append(f'--note が無いのに「訂正」の枠がある: {p["correction"][:40]}')
            elif want:
                got = p['correction'].replace('\n', ' ')
                miss = [w for w in want if w not in got]
                if miss:
                    out.append(f'「訂正」の枠の中身が --note の文と違う。無い文: {miss[0][:30]}… 枠: {p["correction"][:40]}')
    return out


def check_pdf(path, expect=None):
    return problems(parse(pdf_text(path)), expect)


# ---- 渡す前の関門（手で使う） ----
def _state():
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def render(pdf):
    out_dir = Path(os.environ.get('CLAUDE_SCRATCHPAD') or '/tmp') / 'slip_check'
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / (Path(pdf).stem + f'_{int(time.time())}')
    import pypdf
    n = len(pypdf.PdfReader(str(pdf)).pages)
    # 見るのは最初のページ（合計・訂正の枠）と最後のページ（出勤の表の終わり・相殺）
    for pg in sorted({1, n}):
        subprocess.run(['pdftoppm', '-r', '70', '-f', str(pg), '-l', str(pg), '-png', str(pdf), str(stem)], check=True)
    return sorted(str(x) for x in out_dir.glob(stem.name + '*.png'))


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    if not args:
        print(__doc__); return 2
    pdf = Path(args[0]).expanduser().resolve()
    if not pdf.exists():
        print(f'PDFが無い: {pdf}'); return 2
    probs = check_pdf(pdf)
    if '--seen' in sys.argv:
        st = _state().get(str(pdf))
        if not st or st.get('mtime') != pdf.stat().st_mtime:
            print('先に python3 slip_check.py <PDF> を通して画像を出し、Read で開いてから --seen'); return 1
        unseen = [x for x in st['png'] if not os.path.exists(x) or os.stat(x).st_atime <= st['made'] + 0.5]
        if probs or unseen:
            for x in probs: print(' -', x)
            for x in unseen: print(f' - 画像を開いていない: {x}')
            return 1
        print(f'✅ 明細 OK（検算が合い、{len(st["png"])}ページの画像を開いた）: {pdf.name}')
        return 0
    png = render(pdf)
    s = _state(); s[str(pdf)] = {'png': png, 'made': time.time(), 'mtime': pdf.stat().st_mtime}
    STATE.parent.mkdir(parents=True, exist_ok=True); STATE.write_text(json.dumps(s, ensure_ascii=False, indent=1))
    if probs:
        print('🚨 明細の検算が合わない:')
        for x in probs: print(' -', x)
    else:
        print('検算は合っている。次に下の画像を Read で開いて見てから、同じPDFで --seen を付けて通す（それで「✅ 明細 OK」）')
    for x in png: print(x)
    return 1 if probs else 0


if __name__ == '__main__':
    sys.exit(main())
