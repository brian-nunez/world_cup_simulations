#!/usr/bin/env python3
"""Shared config and data loaders for the 2026 World Cup forecast pipeline.

Used by both fetch_elo_data.py (downloads data) and wc2026_forecast.py (builds
the workbook). Keeping it here means the team list / group draw / file naming
rules live in exactly one place.
"""
import os, csv, io, unicodedata

HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, 'data')
ELO_BASE = 'https://www.eloratings.net/'

# 2026 FIFA World Cup final draw (Dec 5 2025): 48 teams, 12 groups A-L.
GROUPS = {
    'A': ['MX', 'ZA', 'KR', 'CZ'],
    'B': ['CA', 'BA', 'QA', 'CH'],
    'C': ['BR', 'MA', 'HT', 'SQ'],
    'D': ['US', 'PY', 'AU', 'TR'],
    'E': ['DE', 'CW', 'CI', 'EC'],
    'F': ['NL', 'JP', 'SE', 'TN'],
    'G': ['BE', 'EG', 'IR', 'NZ'],
    'H': ['ES', 'CV', 'SA', 'UY'],
    'I': ['FR', 'SN', 'IQ', 'NO'],
    'J': ['AR', 'DZ', 'AT', 'JO'],
    'K': ['PT', 'CD', 'UZ', 'CO'],
    'L': ['EN', 'HR', 'GH', 'PA'],
}
# Preferred display names where they differ from eloratings' English label.
DISPLAY = {'TR': 'Türkiye', 'CW': 'Curaçao', 'CI': "Côte d'Ivoire",
           'CV': 'Cabo Verde', 'IR': 'IR Iran', 'CD': 'DR Congo',
           'KR': 'South Korea', 'CZ': 'Czechia', 'US': 'United States'}
HOSTS = {'US', 'MX', 'CA'}                 # 2026 co-hosts (home advantage)

ALL = [c for cs in GROUPS.values() for c in cs]
team_group = {c: g for g, cs in GROUPS.items() for c in cs}


def unaccent(s):
    """Strip accents: 'Curaçao' -> 'Curacao'."""
    return ''.join(ch for ch in unicodedata.normalize('NFKD', s)
                   if not unicodedata.combining(ch))


def slug(name):
    """eloratings per-country file slug: 'United States' -> 'United_States'."""
    return unaccent(name).replace(' ', '_')


def load_names(data_dir=DATA_DIR):
    """code -> canonical English name, from en.teams.tsv."""
    name = {}
    with open(os.path.join(data_dir, 'en.teams.tsv'), encoding='utf-8') as f:
        for row in csv.reader(f, delimiter='\t'):
            if len(row) >= 2:
                name[row[0]] = row[1]
    return name


def load_ratings(data_dir=DATA_DIR):
    """Parse World.tsv. Returns dicts keyed by team code:
    elo, rank, matches_played, goals_for, goals_against."""
    elo = {}; rank = {}; mp = {}; gf = {}; ga = {}
    with open(os.path.join(data_dir, 'World.tsv'), encoding='utf-8') as f:
        for row in csv.reader(f, delimiter='\t'):
            if len(row) >= 31 and row[3].lstrip('-').isdigit():
                c = row[2]
                elo[c] = int(row[3]); rank[c] = int(row[0])
                mp[c] = int(row[22])          # all-time matches played
                gf[c] = int(row[29])          # all-time goals for
                ga[c] = int(row[30])          # all-time goals against
    return elo, rank, mp, gf, ga


def parse_history(data_dir, code, name):
    """Parse a per-country match-history file into a list of dicts (oldest first).

    Each eloratings row: Y M D team1 team2 score1 score2 type venue ... eloA eloB
    Returns matches from THIS team's perspective: date, opp, gf, ga, type, venue.
    """
    path = os.path.join(data_dir, slug(name) + '.tsv')
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding='utf-8') as f:
        for row in csv.reader(f, delimiter='\t'):
            if len(row) < 8 or not row[0].isdigit():
                continue
            y, m, d, t1, t2, s1, s2, typ = row[:8]
            venue = row[8] if len(row) > 8 else ''
            try:
                s1, s2 = int(s1), int(s2)
            except ValueError:
                continue
            # cols 10/11 = team1/team2 Elo rating AFTER the match
            def _elo(idx):
                try:
                    return int(row[idx])
                except (IndexError, ValueError):
                    return None
            if code == t1:
                opp, g_for, g_against, rating = t2, s1, s2, _elo(10)
            elif code == t2:
                opp, g_for, g_against, rating = t1, s2, s1, _elo(11)
            else:
                continue
            out.append({'date': f'{y}-{m}-{d}', 'year': int(y), 'opp': opp,
                        'gf': g_for, 'ga': g_against, 'type': typ,
                        'venue': venue, 'elo': rating})
    return out
