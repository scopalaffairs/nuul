"""Read complete conversations, never treat the three-message list as a corpus."""
import argparse
import json
import urllib.request
from pathlib import Path
from urllib.parse import quote


def pull(fetch):
    ids = {}
    for attempt in range(3):
        before = len(ids)
        offset = 0
        while True:
            page = fetch(f'/api/conversations?limit=100&offset={offset}')
            if not isinstance(page, list):
                raise ValueError('conversation inventory is not a list')
            for item in page:
                ids[item['id']] = True
            if len(page) < 100:
                break
            offset += 100
        if attempt and len(ids) == before:
            break
    else:
        raise ValueError('conversation inventory still changing; retry required')
    for cid in ids:
        conversation = fetch('/api/conversations/'+quote(str(cid), safe=''))
        if len(conversation['messages']) != conversation['message_count']:
            raise ValueError('complete conversation message count mismatch')
        yield conversation


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--base', default='http://127.0.0.1:8000')
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    def fetch(path):
        with urllib.request.urlopen(args.base.rstrip('/')+path, timeout=120) as r:
            return json.load(r)
    temp = args.out.with_suffix(args.out.suffix+'.tmp')
    try:
        with temp.open('w', encoding='utf-8') as f:
            temp.chmod(0o600)
            f.write('[')
            count = 0
            for c in pull(fetch):
                if count:
                    f.write(',\n')
                json.dump(c, f, ensure_ascii=False)
                count += 1
            f.write(']\n')
        temp.replace(args.out)
        print(json.dumps({'conversations': count, 'complete_details': True}))
    except Exception:
        temp.unlink(missing_ok=True)
        raise


if __name__ == '__main__':
    main()
