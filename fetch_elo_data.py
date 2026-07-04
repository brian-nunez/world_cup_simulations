#!/usr/bin/env python3
"""Download current ratings AND full match history from eloratings.net.

Pulls into ./data :
  - World.tsv                  current world ratings (all teams)
  - en.teams.tsv, teams.tsv    team-code -> name maps / aliases
  - <Country>.tsv              full all-time match history for each of the 48
                               World Cup teams (date, score, type, venue, Elo)
  - <year>.tsv                 (optional, --years) end-of-year ranking snapshots
  - manifest.json              what was fetched, when, and byte sizes

Re-run any time the site updates (e.g. after matches) to refresh the data.

Usage:
  python fetch_elo_data.py                 # ratings + 48-team history
  python fetch_elo_data.py --years 2014-   # also year snapshots 2014..now
"""
import os, sys, json, time, argparse, datetime, urllib.request, urllib.error
import wc_common as wc

UA = {'User-Agent': 'Mozilla/5.0 (wc2026-forecast data fetcher)'}


def download(name, dest_dir, retries=3, pause=0.4):
    """Fetch eloratings file `name` into dest_dir. Returns bytes written or None."""
    url = wc.ELO_BASE + name
    for attempt in range(1, retries + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            data = urllib.request.urlopen(req, timeout=30).read()
            with open(os.path.join(dest_dir, name), 'wb') as f:
                f.write(data)
            time.sleep(pause)                       # be polite to the server
            return len(data)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None                         # missing file, don't retry
            err = e
        except Exception as e:                      # noqa: BLE001
            err = e
        if attempt < retries:
            time.sleep(pause * attempt * 2)
    print(f'  ! failed: {name} ({err})', file=sys.stderr)
    return None


def parse_year_range(spec):
    """'2014-' -> [2014..thisyear]; '2010-2015' -> [2010..2015]; '2020' -> [2020]."""
    now = datetime.date.today().year
    if '-' in spec:
        a, b = spec.split('-', 1)
        a = int(a); b = int(b) if b.strip() else now
        return list(range(a, b + 1))
    return [int(spec)]


def main():
    ap = argparse.ArgumentParser(description='Pull eloratings.net data.')
    ap.add_argument('--data', default=wc.DATA_DIR, help='output directory')
    ap.add_argument('--years', help='also fetch year snapshots, e.g. "2014-" '
                                     'or "2010-2015"')
    args = ap.parse_args()

    os.makedirs(args.data, exist_ok=True)
    started = datetime.datetime.now().isoformat(timespec='seconds')
    manifest = {'fetched_at': started, 'source': wc.ELO_BASE, 'files': {}}

    # 1) core files
    print('Fetching core ratings + name maps...')
    for name in ('World.tsv', 'en.teams.tsv', 'teams.tsv'):
        n = download(name, args.data)
        manifest['files'][name] = n
        print(f'  {name:18} {"%d bytes" % n if n else "MISSING"}')

    if manifest['files'].get('en.teams.tsv') is None:
        sys.exit('Could not fetch en.teams.tsv — cannot resolve country names.')
    names = wc.load_names(args.data)

    # 2) per-country full match history for the 48 World Cup teams
    print('\nFetching match history for 48 World Cup teams...')
    ok = 0
    for code in wc.ALL:
        label = names.get(code, code)
        fname = wc.slug(label) + '.tsv'
        n = download(fname, args.data)
        manifest['files'][fname] = n
        status = '%6d B' % n if n else 'MISSING'
        print(f'  {code:3} {label:24} {fname:28} {status}')
        if n:
            ok += 1
    print(f'  -> {ok}/{len(wc.ALL)} history files retrieved')

    # 3) optional year snapshots (ranking history)
    if args.years:
        years = parse_year_range(args.years)
        print(f'\nFetching {len(years)} year snapshots ({years[0]}..{years[-1]})...')
        for y in years:
            n = download(f'{y}.tsv', args.data)
            manifest['files'][f'{y}.tsv'] = n

    with open(os.path.join(args.data, 'manifest.json'), 'w') as f:
        json.dump(manifest, f, indent=2)
    print(f'\nDone. Data in {args.data}  (manifest.json written, {started})')


if __name__ == '__main__':
    main()
