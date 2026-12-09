#!/usr/bin/env python3
"""税理士用のCSV（売上日報の「税理士用」タブと同じもの）を Google ドライブの税理士さん共有フォルダに置く。

  python3 tax_csv.py 2026-11 [--dry]

毎月5日 9:00 JST に GitHub Actions（tax_csv.yml）が先月分を置く（2026-12-07 彩さん
「⑥売上表 ここに毎月の税理士用のCSVを自動で保存してほしい　支払い方法が終わった後がいいから、翌月5日に保存」）。
中身は画面の「CSVを出す」と同じ（exportCsv・UTF-8 BOM付き・返金の行も入る）。同じ名前があれば差し替える。
⚠️ このリポジトリは公開。ログには件数だけを出し、お客様の名前は出さない。
"""
import json, sys, urllib.request, urllib.parse
from pathlib import Path
from salary_slip import app, gtoken, tax_share_period_child

# 置き場所：マイドライブ ＞ ☆山形さん共有 ＞ その月の期のフォルダ ＞ ⑥売上表（山形さん＝税理士事務所と共有）。
# 期は9月始まり（2026-09〜2027-08＝6期）で、名前の先頭の数字＋「期」で探す（2026-12-09 彩さん
# 「山形さん共有フォルダに格納するものは指示なくても全てそうしてほしい」）。無ければ止めて🚨。
HERE = Path(__file__).resolve().parent


def upload_csv(path: Path, month: str):
    at = gtoken()
    H = {'Authorization': 'Bearer ' + at}
    def j(url, method='GET', body=None, headers=None):
        data = json.dumps(body).encode() if isinstance(body, dict) else body
        h = dict(H); h.update(headers or {})
        if isinstance(body, dict): h['Content-Type'] = 'application/json'
        return json.load(urllib.request.urlopen(urllib.request.Request(url, data=data, method=method, headers=h)))
    fid, _label = tax_share_period_child(month, lambda x: '売上表' in x, '⑥売上表')
    chk = j(f'https://www.googleapis.com/drive/v3/files/{fid}?fields=id,name,trashed')
    if chk.get('trashed'):
        raise SystemExit(f'⛔ 置き場のフォルダ（{fid}）がゴミ箱にある。置き場所を確認してから実行する')
    q = urllib.parse.urlencode({'q': f"name='{path.name}' and '{fid}' in parents and trashed=false", 'fields': 'files(id)'})
    old = j('https://www.googleapis.com/drive/v3/files?' + q).get('files', [])
    boundary = 'xxBOUNDARYxx'
    meta = json.dumps({'name': path.name, 'mimeType': 'text/csv', **({} if old else {'parents': [fid]})}).encode()
    body = (b'--' + boundary.encode() + b'\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n' + meta +
            b'\r\n--' + boundary.encode() + b'\r\nContent-Type: text/csv\r\n\r\n' + path.read_bytes() +
            b'\r\n--' + boundary.encode() + b'--')
    hdr = {'Content-Type': f'multipart/related; boundary={boundary}'}
    if old:
        r = j(f'https://www.googleapis.com/upload/drive/v3/files/{old[0]["id"]}?uploadType=multipart&fields=id,webViewLink', 'PATCH', body, hdr)
        print(f'差し替えました（{chk["name"]}）: {r.get("webViewLink", "")}')
    else:
        r = j('https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,webViewLink', 'POST', body, hdr)
        print(f'置きました（{chk["name"]}）: {r.get("webViewLink", "")}')
    return r


def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    dry = '--dry' in sys.argv
    if not args:
        raise SystemExit('使い方: python3 tax_csv.py 2026-11 [--dry]')
    month = args[0]
    r = app('exportCsv', month=month)
    lines = r['csv'].split('\r\n')
    rows = len(lines) - 1
    refunds = sum(1 for l in lines[1:] if ',返金,' in l)
    print(f'{month}: {rows}行（うち返金 {refunds}行）→ {r["filename"]}')
    if rows < 1:
        raise SystemExit(f'⛔ {month} の売上が0行。支払方法の入力や取り込みが済んでいない可能性があるので置きません')
    out = HERE / 'out'; out.mkdir(exist_ok=True)
    path = out / r['filename']
    path.write_text('﻿' + r['csv'], encoding='utf-8')
    if dry:
        print('⚠️ 読むだけで置きません（dry）')
        return
    upload_csv(path, month)


if __name__ == '__main__':
    main()
