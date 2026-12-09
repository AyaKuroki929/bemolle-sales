#!/usr/bin/env python3
"""税理士（山形さん）との共有フォルダに、新しい期のフォルダを前の期と同じ形（フォルダだけ・中は空）で作る。

  python3 make_period_folder.py            # 今日の日付から作る期を決める（8月25日に自動で動く＝9月から始まる次の期）
  python3 make_period_folder.py --period 7 --dry   # 作る予定を見るだけ

2026-12-09 彩さん「同じフォルダを作ることできる？中身は全て同じフォルダ、空で」「名前は『７期』にしてほしい　☆進行期は9月に入ってから私が作る！　作るのは8月25日」。
期は9月始まり（2026年9月〜2027年8月＝6期）。作るのは全角数字の「{N}期」（例「７期」）、手本は名前の先頭が「{N-1}期」のフォルダ（全角数字も可）。
既に「{N}期」があれば、手本に比べて足りないフォルダだけ作る。手本が無い・2つ以上ある時は止める（ジョブ失敗＝🚨LINE）。
"""
import json, sys, re, datetime, urllib.request, urllib.parse
from salary_slip import gtoken, TAX_SHARE_ROOT_ID

FOLDER = 'application/vnd.google-apps.folder'
Z = str.maketrans('０１２３４５６７８９', '0123456789')


def main():
    dry = '--dry' in sys.argv
    if '--period' in sys.argv:
        n = int(sys.argv[sys.argv.index('--period') + 1])
    else:
        t = datetime.date.today()
        n = (t.year - 2020) if t.month >= 9 else (t.year - 2021)
        if t.month < 9:
            n += 1          # 9月より前に動かした時は、次に始まる期を作る
    root = sys.argv[sys.argv.index('--root') + 1] if '--root' in sys.argv else TAX_SHARE_ROOT_ID
    H = {'Authorization': 'Bearer ' + gtoken()}

    def children(pid):
        q = urllib.parse.urlencode({'q': f"'{pid}' in parents and trashed=false and mimeType='{FOLDER}'",
                                    'fields': 'files(id,name)', 'pageSize': 200})
        return json.load(urllib.request.urlopen(urllib.request.Request(
            'https://www.googleapis.com/drive/v3/files?' + q, headers=H)))['files']

    def mk(name, parent):
        if dry:
            return 'dry'
        body = json.dumps({'name': name, 'mimeType': FOLDER, 'parents': [parent]}).encode()
        return json.load(urllib.request.urlopen(urllib.request.Request(
            'https://www.googleapis.com/drive/v3/files?fields=id', data=body, method='POST',
            headers=dict(H, **{'Content-Type': 'application/json'}))))['id']

    def period_no(name):
        m = re.match(r'\s*([0-9０-９]+)期', name)
        return int(m.group(1).translate(Z)) if m else None

    top = children(root)
    src = [f for f in top if period_no(f['name']) == n - 1]
    if len(src) != 1:
        raise SystemExit(f'⛔ 手本の「{n-1}期」のフォルダが {len(src)} 個（1個のはず）。作りませんでした')
    cur = [f for f in top if period_no(f['name']) == n]
    if len(cur) > 1:
        raise SystemExit(f'⛔ 「{n}期」のフォルダが {len(cur)} 個ある。作りませんでした')
    made = [0]

    def ensure(src_id, dst_id, depth):
        """手本の中のフォルダを、作る側に無い物だけ作る（請求書の道具が先に一部を作っていても埋める）"""
        have = {c['name'].strip(): c['id'] for c in children(dst_id)} if dst_id and dst_id != 'dry' else {}
        for c in sorted(children(src_id), key=lambda x: x['name']):
            nm = c['name'].strip()
            if nm in have:
                nid = have[nm]
            else:
                nid = mk(c['name'], dst_id)
                made[0] += 1
                print('  ' * depth + '・' + c['name'])
            ensure(c['id'], nid, depth + 1)

    if cur:
        new_id = cur[0]['id']
        print(f'「{cur[0]["name"]}」はあるので、手本（{src[0]["name"]}）に比べて足りないフォルダだけ作ります' + ('［見るだけ］' if dry else ''))
    else:
        zen = str(n).translate(str.maketrans('0123456789', '０１２３４５６７８９'))
        new_id = mk(f'{zen}期', root)
        made[0] += 1
        print(f'「{zen}期」を作ります（手本：{src[0]["name"]}）' + ('［見るだけ］' if dry else ''))
    ensure(src[0]['id'], new_id, 1)
    print(f'フォルダ {made[0]} 個' + ('を作る予定' if dry else 'を作りました') if made[0] else '足りないフォルダはありませんでした')

if __name__ == '__main__':
    main()
