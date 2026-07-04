#!/usr/bin/env python3
"""2026 World Cup forecast -> timestamped Excel workbook.

Reads the data pulled by fetch_elo_data.py (./data) and builds a workbook with:
  - Team Elo ratings (live from eloratings.net)
  - Win/Draw/Loss probability for every group-stage match
  - A full 48x48 head-to-head knockout win-probability matrix
  - Monte Carlo simulation of the whole tournament (group + knockout): odds to
    advance / reach each round / win the title
  - A host-advantage scenario (+100 Elo for USA/Mexico/Canada) vs neutral baseline
  - Expected goals per country (all-time rates + simulated tournament goals)
  - Recent form per country from match history (last N non-2026-WC matches)

Each run writes a NEW file named with a timestamp, so re-running after the site
updates produces a fresh sheet without clobbering earlier ones.

Model
-----
Elo expected score:  E_A = 1 / (1 + 10**(-(R_A - R_B)/400))   (d += 100 if home)
Goals: independent Poisson, supremacy s=(R_A-R_B)/200, mean total mu=2.6,
       lambda_A = max(0.15,(mu+s)/2), lambda_B = max(0.15,(mu-s)/2).
The forecast never reads actual 2026 tournament results; it works off Elo only.

Usage:
  python wc2026_forecast.py                 # 1,000,000 sims/scenario
  python wc2026_forecast.py --sims 50000    # faster
"""
import math, random, os, sys, argparse, datetime
from collections import defaultdict
import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
import wc_common as wc

random.seed(42)
np.random.seed(42)

# ---------------------------------------------------------------- args / data
ap = argparse.ArgumentParser()
ap.add_argument('--sims', type=int, default=1_000_000, help='Monte Carlo runs/scenario')
ap.add_argument('--data', default=wc.DATA_DIR, help='input data directory')
ap.add_argument('--out', default=wc.HERE, help='output directory for the .xlsx')
ap.add_argument('--form', type=int, default=15, help='recent-form window (matches)')
ap.add_argument('--since', type=int, default=None, metavar='YEAR',
                help='build the model from matches in [YEAR, now] instead of '
                     'lifetime data (rating = avg Elo over the window)')
args = ap.parse_args()
N = args.sims

if not os.path.exists(os.path.join(args.data, 'World.tsv')):
    sys.exit(f'No data in {args.data}. Run:  python fetch_elo_data.py')

NAME = wc.load_names(args.data)
ELO0, RANK0, MP0, GF0, GA0 = wc.load_ratings(args.data)      # lifetime / current
GROUPS, ALL, team_group, HOSTS = wc.GROUPS, wc.ALL, wc.team_group, wc.HOSTS
nm = lambda c: wc.DISPLAY.get(c, NAME.get(c, c))

missing = [c for c in ALL if c not in ELO0]
if missing:
    sys.exit('Missing ratings for: ' + ', '.join(missing) + ' — re-run fetch.')

def team_stats(since):
    """Return (elo, rank, mp, gf, ga, basis_label) for the 48 teams.

    since=None -> lifetime: current Elo + all-time goal aggregates (World.tsv).
    since=YEAR -> window:   per team, average post-match Elo and goal rates over
                  matches in [YEAR, now], excluding 2026 World Cup games (so the
                  forecast still ignores the actual tournament results)."""
    if since is None:
        return ELO0, RANK0, MP0, GF0, GA0, 'all-time'
    elo = {}; mp = {}; gf = {}; ga = {}
    for c in ALL:
        sel = [m for m in wc.parse_history(args.data, c, NAME.get(c, c))
               if m['year'] >= since and m['elo'] is not None
               and not (m['year'] == 2026 and m['type'] == 'WC')]
        if not sel:                                  # no data in window -> fall back
            elo[c], mp[c], gf[c], ga[c] = ELO0[c], MP0[c], GF0[c], GA0[c]
            print(f'  ! {nm(c)}: no matches since {since}; using lifetime data')
            continue
        elo[c] = round(sum(m['elo'] for m in sel) / len(sel))
        mp[c] = len(sel)
        gf[c] = sum(m['gf'] for m in sel)
        ga[c] = sum(m['ga'] for m in sel)
    rank = {c: i for i, c in enumerate(sorted(ALL, key=lambda c: -elo[c]), 1)}
    return elo, rank, mp, gf, ga, f'since {since}'

ELO, RANK, MP, GF, GA, BASIS = team_stats(args.since)
elo = {c: ELO[c] for c in ALL}
print(f'Model basis: {BASIS} data')

# ---------------------------------------------------------------- model
MU = 2.6
def lambdas(ra, rb):
    s = (ra - rb) / 200.0
    return max(0.15, (MU + s) / 2), max(0.15, (MU - s) / 2)

def wdl(ra, rb, kmax=11):
    la, lb = lambdas(ra, rb)
    pa = [math.exp(-la) * la**k / math.factorial(k) for k in range(kmax)]
    pb = [math.exp(-lb) * lb**k / math.factorial(k) for k in range(kmax)]
    w = d = l = 0.0
    for i in range(kmax):
        for j in range(kmax):
            p = pa[i] * pb[j]
            if i > j: w += p
            elif i == j: d += p
            else: l += p
    return w, d, l

lam = {(a, b): lambdas(elo[a], elo[b]) for a in ALL for b in ALL if a != b}

# R32 bracket structure (group positions). 3rd-place slots = best 3rds.
R32 = [
    (('R','A'),('R','B')), (('W','C'),('R','F')), (('W','E'),('3',0)),
    (('W','F'),('R','C')), (('R','E'),('R','I')), (('W','I'),('3',1)),
    (('W','A'),('3',2)),   (('W','L'),('3',3)),   (('W','G'),('3',4)),
    (('W','D'),('3',5)),   (('W','H'),('R','J')), (('R','K'),('R','L')),
    (('W','B'),('3',6)),   (('R','D'),('R','G')), (('W','J'),('R','H')),
    (('W','K'),('3',7)),
]

# ---------------------------------------------------------------- simulation
HOME_ADV = 100
def eff(a, b):
    return elo[a] + HOME_ADV if (a in HOSTS and b not in HOSTS) else elo[a]
lam_home = {(a,b): lambdas(eff(a,b), eff(b,a)) for a in ALL for b in ALL if a != b}
def expscore_v(a, b, home):
    ra, rb = (eff(a,b), eff(b,a)) if home else (elo[a], elo[b])
    return 1.0 / (1.0 + 10 ** (-(ra - rb) / 400.0))
def expscore(ra, rb):
    return 1.0 / (1.0 + 10 ** (-(ra - rb) / 400.0))

def run(N, L, home, track):
    reach = {c:{k:0 for k in ('advance','win_group','R16','QF','SF','Final','Champion')}
             for c in ALL}
    pts_sum = defaultdict(float)
    gfor = defaultdict(float); gagn = defaultdict(float); mp = defaultdict(float)
    def match(a, b):
        la, lb = L[(a, b)]
        ga, gb = int(np.random.poisson(la)), int(np.random.poisson(lb))
        if track:
            gfor[a]+=ga; gfor[b]+=gb; gagn[a]+=gb; gagn[b]+=ga; mp[a]+=1; mp[b]+=1
        if ga > gb: return a
        if gb > ga: return b
        return a if random.random() < expscore_v(a, b, home) else b
    for _ in range(N):
        winners, runners, thirds = {}, {}, []
        for g, cs in GROUPS.items():
            pts={c:0 for c in cs}; gd={c:0 for c in cs}; gf={c:0 for c in cs}
            for i in range(4):
                for j in range(i+1, 4):
                    a, b = cs[i], cs[j]
                    la, lb = L[(a, b)]
                    ga, gb = int(np.random.poisson(la)), int(np.random.poisson(lb))
                    if track:
                        gfor[a]+=ga; gfor[b]+=gb; gagn[a]+=gb; gagn[b]+=ga
                        mp[a]+=1; mp[b]+=1
                    gf[a]+=ga; gf[b]+=gb; gd[a]+=ga-gb; gd[b]+=gb-ga
                    if ga>gb: pts[a]+=3
                    elif gb>ga: pts[b]+=3
                    else: pts[a]+=1; pts[b]+=1
            order = sorted(cs, key=lambda c:(pts[c],gd[c],gf[c],random.random()),
                           reverse=True)
            for c in cs: pts_sum[c]+=pts[c]
            winners[g]=order[0]; runners[g]=order[1]
            reach[order[0]]['win_group']+=1
            reach[order[0]]['advance']+=1; reach[order[1]]['advance']+=1
            thirds.append((order[2], pts[order[2]], gd[order[2]], gf[order[2]]))
        thirds.sort(key=lambda t:(t[1],t[2],t[3],random.random()), reverse=True)
        best3=[t[0] for t in thirds[:8]]
        for c in best3: reach[c]['advance']+=1
        slot={('W',g):winners[g] for g in GROUPS}
        slot.update({('R',g):runners[g] for g in GROUPS})
        for i,c in enumerate(best3): slot[('3',i)]=c
        alive=[match(slot[x], slot[y]) for x,y in R32]
        for c in alive: reach[c]['R16']+=1
        for rnd in ['QF','SF','Final']:
            alive=[match(alive[i], alive[i+1]) for i in range(0,len(alive),2)]
            for c in alive: reach[c][rnd]+=1
        reach[match(alive[0], alive[1])]['Champion']+=1
    return reach, pts_sum, gfor, gagn, mp

print(f'Running {N:,} neutral simulations...')
reach, pts_sum, _, _, _ = run(N, lam, False, False)
print(f'Running {N:,} host-advantage simulations...')
reach_h, pts_h, gfor_h, gagn_h, mp_h = run(N, lam_home, True, True)

# ---------------------------------------------------------------- recent form
# Last `args.form` matches per team, EXCLUDING 2026 World Cup games so the
# forecast stays consistent with "ignore actual tournament results so far".
form = {}
for c in ALL:
    hist = wc.parse_history(args.data, c, NAME.get(c, c))
    hist = [m for m in hist if not (m['year'] == 2026 and m['type'] == 'WC')]
    recent = hist[-args.form:]
    if recent:
        w = sum(1 for m in recent if m['gf'] > m['ga'])
        d = sum(1 for m in recent if m['gf'] == m['ga'])
        gf = sum(m['gf'] for m in recent); ga = sum(m['ga'] for m in recent)
        form[c] = {'n': len(recent), 'w': w, 'd': d, 'l': len(recent)-w-d,
                   'gf': gf/len(recent), 'ga': ga/len(recent),
                   'last': recent[-1]['date']}
    else:
        form[c] = {'n': 0, 'w': 0, 'd': 0, 'l': 0, 'gf': 0, 'ga': 0, 'last': '—'}

# ============================================================ WORKBOOK
wb = Workbook()
H1 = Font(bold=True, color='FFFFFF', size=12)
HF = PatternFill('solid', fgColor='1F4E78')
center = Alignment(horizontal='center')
pct = '0.0%'

def style_header(ws, ncol, row=1, fill=HF):
    for c in range(1, ncol+1):
        cell = ws.cell(row=row, column=c)
        cell.font = H1; cell.fill = fill; cell.alignment = center

def autofit(ws, widths):
    for i,w in enumerate(widths,1):
        ws.column_dimensions[get_column_letter(i)].width = w

# basis-dependent column labels
elo_label  = 'Elo Rating' if args.since is None else f'Avg Elo ({BASIS})'
rank_label = 'World Rank' if args.since is None else f'Rank ({BASIS})'
gf_label   = 'All-time GF/game' if args.since is None else f'GF/game ({BASIS})'
ga_label   = 'All-time GA/game' if args.since is None else f'GA/game ({BASIS})'
mp_label   = 'Hist. matches' if args.since is None else f'Matches ({BASIS})'

# ---- Sheet 1: Teams & Elo
ws = wb.active; ws.title = 'Teams & Elo'
ws.append(['Group','Team','Code',elo_label,rank_label])
style_header(ws,5)
for g,cs in GROUPS.items():
    for c in sorted(cs, key=lambda c:-elo[c]):
        ws.append([g, nm(c), c, elo[c], RANK[c]])
ws.freeze_panes='A2'; autofit(ws,[8,26,8,12,12])

# ---- Sheet 2: Group match probabilities
ws = wb.create_sheet('Group Match Probs')
ws.append(['Every group-stage match — win/draw/loss from Elo (neutral venue). '
           'Knockout matchups are dynamic; see Head-to-Head Matrix & Monte Carlo.'])
ws.merge_cells('A1:J1'); ws['A1'].font=Font(bold=True,italic=True)
hdr=['Group','Team A','Elo A','Team B','Elo B','P(A win)','P(Draw)','P(B win)','xG A','xG B']
ws.append(hdr); style_header(ws,len(hdr),row=2)
for g,cs in GROUPS.items():
    for i in range(4):
        for j in range(i+1,4):
            a,b=cs[i],cs[j]
            w,d,l=wdl(elo[a],elo[b]); la,lb=lambdas(elo[a],elo[b])
            ws.append([g,nm(a),elo[a],nm(b),elo[b],w,d,l,round(la,2),round(lb,2)])
for r in range(3, ws.max_row+1):
    for col in (6,7,8): ws.cell(r,col).number_format=pct
ws.freeze_panes='A3'; autofit(ws,[7,20,8,20,8,11,11,11,8,8])

# ---- Sheet 3: Group forecast (Monte Carlo)
ws = wb.create_sheet('Group Forecast')
ws.append(['Group','Team','Elo','Avg Pts','Win Group %','Advance %']); style_header(ws,6)
for g,cs in GROUPS.items():
    for c in sorted(cs,key=lambda c:-reach[c]['advance']):
        ws.append([g,nm(c),elo[c],round(pts_sum[c]/N,2),
                   reach[c]['win_group']/N, reach[c]['advance']/N])
for r in range(2,ws.max_row+1):
    for col in (5,6): ws.cell(r,col).number_format=pct
ws.freeze_panes='A2'; autofit(ws,[7,22,8,10,12,11])

# ---- Sheet 4: Title odds (Monte Carlo, neutral)
ws = wb.create_sheet('Title Odds (Monte Carlo)')
ws.append([f'Monte Carlo of the full tournament — {N:,} runs (neutral venue). '
           f'Model basis: {BASIS} data.'])
ws.merge_cells('A1:J1'); ws['A1'].font=Font(bold=True,italic=True)
hdr=['Rank','Team','Group','Elo','Advance %','Reach R16 %','Reach QF %',
     'Reach SF %','Reach Final %','Champion %']
ws.append(hdr); style_header(ws,len(hdr),row=2)
for rk,c in enumerate(sorted(ALL,key=lambda c:-reach[c]['Champion']),1):
    r=reach[c]
    ws.append([rk,nm(c),team_group[c],elo[c],r['advance']/N,r['R16']/N,
               r['QF']/N,r['SF']/N,r['Final']/N,r['Champion']/N])
for row in range(3,ws.max_row+1):
    for col in range(5,11): ws.cell(row,col).number_format=pct
ws.freeze_panes='A3'; autofit(ws,[6,22,7,8,11,12,11,11,13,12])

# ---- Sheet 5: Head-to-Head knockout matrix
ws = wb.create_sheet('Head-to-Head Matrix')
ws.append(["Knockout win probability for any matchup (row team beats column team, "
           "incl. extra time/penalties). Read across the row."])
ws.merge_cells('A1:AZ1'); ws['A1'].font=Font(bold=True,italic=True)
order=sorted(ALL,key=lambda c:-elo[c])
ws.append(['']+[nm(c) for c in order]); style_header(ws,len(order)+1,row=2)
ws.cell(2,1).value='beats →'
for c in order:
    ws.append([nm(c)]+['' if c==d else round(expscore(elo[c],elo[d]),3) for d in order])
for r in range(3,ws.max_row+1):
    ws.cell(r,1).font=Font(bold=True)
    for col in range(2,len(order)+2):
        cell=ws.cell(r,col); cell.number_format='0%'
        if isinstance(cell.value,(int,float)):
            v=cell.value; g=int(255-(v*120)); rr=int(255-((1-v)*120))
            cell.fill=PatternFill('solid',fgColor=f'{rr:02X}{g:02X}A0')
ws.freeze_panes='B3'; ws.column_dimensions['A'].width=18
for i in range(2,len(order)+2): ws.column_dimensions[get_column_letter(i)].width=6

# ---- Sheet 6: Host advantage impact
ws = wb.create_sheet('Host Advantage Impact')
ws.append(['Home-field advantage (+100 Elo) for co-hosts USA / Mexico / Canada vs '
           'neutral baseline.'])
ws.merge_cells('A1:J1'); ws['A1'].font=Font(bold=True,italic=True)
hdr=['Team','Group','Host','Elo','Champion% (neutral)','Champion% (+host)','Δ Champ',
     'Advance% (neutral)','Advance% (+host)','Δ Adv']
ws.append(hdr); style_header(ws,len(hdr),row=2)
for c in sorted(ALL, key=lambda c:-reach_h[c]['Champion']):
    host='YES' if c in HOSTS else ''
    cb,ch=reach[c]['Champion']/N, reach_h[c]['Champion']/N
    ab,ah=reach[c]['advance']/N, reach_h[c]['advance']/N
    ws.append([nm(c),team_group[c],host,elo[c],cb,ch,ch-cb,ab,ah,ah-ab])
for r in range(3, ws.max_row+1):
    for col in (5,6,7,8,9,10): ws.cell(r,col).number_format=pct
    if ws.cell(r,3).value=='YES':
        for col in range(1,11): ws.cell(r,col).fill=PatternFill('solid',fgColor='FFF2CC')
ws.freeze_panes='A3'; autofit(ws,[20,7,6,8,17,16,10,17,16,10])

# ---- Sheet 7: Expected goals
ws = wb.create_sheet('Expected Goals')
ws.append([f'Expected goals per country. {BASIS.capitalize()} rates from eloratings '
           'match history; projections from the host-advantage Monte Carlo.'])
ws.merge_cells('A1:K1'); ws['A1'].font=Font(bold=True,italic=True)
hdr=['Team','Group','Host',elo_label,gf_label,ga_label,mp_label,
     'Sim xG For/match','Sim xG Against/match','Proj. goals scored (tourn.)',
     'Proj. goals conceded']
ws.append(hdr); style_header(ws,len(hdr),row=2)
for c in sorted(ALL, key=lambda c:-(gfor_h[c]/mp_h[c] if mp_h[c] else 0)):
    host='YES' if c in HOSTS else ''
    xgf=gfor_h[c]/mp_h[c] if mp_h[c] else 0; xga=gagn_h[c]/mp_h[c] if mp_h[c] else 0
    ws.append([nm(c),team_group[c],host,elo[c],round(GF[c]/MP[c],2),round(GA[c]/MP[c],2),
               MP[c],round(xgf,2),round(xga,2),round(gfor_h[c]/N,2),round(gagn_h[c]/N,2)])
for r in range(3, ws.max_row+1):
    if ws.cell(r,3).value=='YES':
        for col in range(1,12): ws.cell(r,col).fill=PatternFill('solid',fgColor='FFF2CC')
ws.freeze_panes='A3'; autofit(ws,[20,7,6,8,16,16,13,16,18,22,20])

# ---- Sheet 8: Recent form (from match history)
ws = wb.create_sheet('Recent Form')
ws.append([f'Form over each team\'s last {args.form} matches (2026 World Cup games '
           'excluded), from eloratings match history.'])
ws.merge_cells('A1:I1'); ws['A1'].font=Font(bold=True,italic=True)
hdr=['Team','Group','Elo','Matches','W','D','L','Goals For/game','Goals Against/game',
     'Most recent match']
ws.append(hdr); style_header(ws,len(hdr),row=2)
for c in sorted(ALL, key=lambda c:-(form[c]['gf']-form[c]['ga'])):
    f=form[c]
    ws.append([nm(c),team_group[c],elo[c],f['n'],f['w'],f['d'],f['l'],
               round(f['gf'],2),round(f['ga'],2),f['last']])
ws.freeze_panes='A3'; autofit(ws,[20,7,8,9,5,5,5,16,18,18])

# ---- Sheet 9: Methodology
ws=wb.create_sheet('Methodology')
ts = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
for r in [
 ['2026 FIFA World Cup — Elo-based forecast'],[''],
 ['Generated', ts],
 ['Data source','eloratings.net (./data, via fetch_elo_data.py)'],
 ['Model basis', f'{BASIS} data' + ('' if args.since is None else
                  f' — rating = avg Elo over matches in [{args.since}, now], '
                  '2026 WC games excluded')],
 ['Teams','48 teams, 12 groups (A–L), Dec 5 2025 final draw'],
 ['','Actual 2026 tournament results are NOT used by the model.'],[''],
 ['Match model'],
 ['Expected score','E_A = 1 / (1 + 10^(-(Ra-Rb)/400))'],
 ['Goals','Independent Poisson; s=(Ra-Rb)/200, mean total 2.6 goals'],
 ['','lambda = max(0.15,(2.6 ± s)/2)'],[''],
 ['Group stage','Round robin 3/1/0. Tiebreak: pts, GD, GF, random'],
 ['Qualification','Top 2 per group + 8 best thirds (32 advance)'],
 ['Knockout','R32→R16→QF→SF→Final; draws decided by Elo-weighted penalties'],
 ['Simulation',f'{N:,} Monte Carlo tournaments per scenario'],[''],
 ['Host advantage','+100 Elo to USA / Mexico / Canada (d += 100 home)'],
 ['Expected goals','All-time GF/GA from eloratings; sim projections from host run'],
 ['Recent form',f'Last {args.form} matches per team, excluding 2026 WC games'],[''],
 ['Note','Bracket pairs R32 sequentially; 3rd-place combination table approximated'],
]:
    ws.append(r)
ws['A1'].font=Font(bold=True,size=14); ws.cell(8,1).font=Font(bold=True,size=12)
autofit(ws,[16,66])

# ---------------------------------------------------------------- save (timestamped)
stamp = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
basis_tag = 'lifetime' if args.since is None else f'since{args.since}'
os.makedirs(args.out, exist_ok=True)
out = os.path.join(args.out, f'WorldCup2026_Forecast_{basis_tag}_{stamp}.xlsx')
wb.save(out)

print('\nSaved:', out)
print('\nHost-advantage impact on the three co-hosts (champion / advance %):')
for c in ['US','MX','CA']:
    print('  %-15s %5.1f%% -> %5.1f%%   advance %3.0f%% -> %3.0f%%' % (
        nm(c),100*reach[c]['Champion']/N,100*reach_h[c]['Champion']/N,
        100*reach[c]['advance']/N,100*reach_h[c]['advance']/N))
print(f'\nTop 10 title contenders WITH host advantage ({N:,} runs):')
for c in sorted(ALL,key=lambda c:-reach_h[c]['Champion'])[:10]:
    print('  %-18s Elo %4d  champ %5.1f%%  final %5.1f%%' % (
        nm(c),elo[c],100*reach_h[c]['Champion']/N,100*reach_h[c]['Final']/N))
