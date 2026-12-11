"""Build Perfect Season's versioned draft pools using Python's standard library.

Download nflverse release CSVs into an input directory: rosters/roster_YEAR.csv
(1920 through the selected season), stats_player/stats_player_reg_YEAR.csv
(1999 onward), snap_counts/snap_counts_YEAR.csv (2012 onward), and
draft_picks/draft_picks.csv. Also place these named files there:
- games.csv: https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv
- fte-games.csv: https://raw.githubusercontent.com/fivethirtyeight/nfl-elo-game/master/data/nfl_games.csv
- historical-coach-results.csv: https://github.com/spatto12/NFLCoaches/blob/77dad63d6f25ed8f734f7fd5648a0f08689f9384/Data%20Cleaning/wins.csv

Run: python scripts/build-perfect-season.py /path/to/inputs --season 2026 --week 14
The week refers to the roster snapshot. Use matching snapshots for the inputs.
"""

import argparse
import csv
import json
import math
import re
import statistics
import unicodedata
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEAMS = json.loads((ROOT / "src/data/draft-duel.json").read_text())["teams"]
POSITIONS = {
    "QB": "QB", "RB": "RB", "FB": "RB", "HB": "RB", "TB": "RB", "WB": "RB", "BB": "RB",
    "WR": "WR", "TE": "TE", "T": "T", "OT": "T", "G": "G", "OG": "G", "C": "C",
    "DE": "EDGE", "DT": "DT", "NT": "DT", "DG": "DT",
    "LB": "LB", "ILB": "LB", "MLB": "LB", "OLB": "LB",
    "CB": "CB", "DB": "CB", "S": "S", "FS": "S", "SS": "S", "SAF": "S",
}
DEFENSIVE = {"EDGE", "DT", "LB", "CB", "S"}
ACTIVE = {"ACT", "INA", "RES", "PUP", "SUS", "NFI"}
ALIASES = {
    "ARI": "ARI", "ARZ": "ARI", "CHC": "ARI", "PHO": "ARI", "POR": "DET",
    "DEC": "CHI", "CHS": "CHI", "CHB": "CHI", "COW": "DAL", "CLV": "CLE",
    "BLT": "BAL", "HST": "HOU", "OAK": "LV", "RAI": "LV", "SD": "LAC",
    "LAR": "LAR", "RAM": "LAR", "SL": "LAR", "TEX": "KC", "NYT": "NYJ", "WAS": "WSH",
}
# The older roster export occasionally reuses codes for unrelated teams.
FIRST = {"BUF": 1960, "CIN": 1968, "CLE": 1946, "DAL": 1960, "DET": 1934,
         "KC": 1963, "MIA": 1966, "MIN": 1961, "WSH": 1932, "NYG": 1925}
# Early head coaches beyond the coverage of the complete modern coach results.
EARLY_COACHES = {
    "CHI": [("George Halas", 1941, 99), ("Paddy Driscoll", 1956, 86)],
    "GB": [("Curly Lambeau", 1929, 98), ("Vince Lombardi", 1962, 99)],
    "CLE": [("Paul Brown", 1948, 99), ("Blanton Collier", 1964, 94)],
    "IND": [("Weeb Ewbank", 1959, 94), ("Don Shula", 1964, 96)],
    "DET": [("Buddy Parker", 1953, 95)],
    "NYG": [("Steve Owen", 1938, 95), ("Jim Lee Howell", 1956, 93)],
    "PHI": [("Greasy Neale", 1949, 96), ("Buck Shaw", 1960, 94)],
    "LAR": [("Clark Shaughnessy", 1949, 89), ("Joe Stydahar", 1951, 91),
            ("Hamp Pool", 1952, 88), ("Sid Gillman", 1955, 90)],
    "LAC": [("Sid Gillman", 1963, 96)],
    "SF": [("Buck Shaw", 1948, 92)],
    "WSH": [("Ray Flaherty", 1942, 95)],
}
BENCHMARKS = json.loads((ROOT / "scripts/perfect-season-rating-benchmarks.json").read_text())
PRODUCTION_SCALE = {"QB": 17.5, "RB": 16, "WR": 14, "TE": 13, "T": 14, "G": 14, "C": 14,
                    "EDGE": 10, "DT": 8, "LB": 10, "CB": 9, "S": 9}


@dataclass(frozen=True)
class PlayerSeason:
    key: str
    name: str
    team: str
    position: str
    production: float
    career_bonus: float
    pedigree_bonus: float
    participation: float
    historical: bool
    current: bool


def rows(path):
    with path.open(newline="", encoding="utf-8-sig") as source:
        yield from csv.DictReader(source)


def norm(name):
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFKD", name).lower())


def amount(row, key):
    value = row.get(key)
    return float(value) if value and value not in {"NA", "NaN"} else 0


def franchise(code, year):
    if code == "CLE" and 1937 <= year <= 1945:
        return "LAR"
    if code == "POR" and 1930 <= year <= 1933:
        return "DET"
    if code == "TEX" and 1960 <= year <= 1962:
        return "KC"
    if code == "BAL" and year < 1996:
        return "IND" if year >= 1953 else None
    if code == "BOS":
        return "NE" if 1960 <= year <= 1970 else "WSH" if 1932 <= year <= 1936 else None
    if code == "HOU" and year < 2002:
        return "TEN" if year >= 1960 else None
    if code == "STL":
        return "LAR" if year >= 1995 else "ARI" if year >= 1960 else None
    if code == "LA":
        return ("LAC" if year == 1960 else "LAR") if year >= 1946 else None
    if code == "NY":
        return "NYG" if year >= 1925 else None
    team = ALIASES.get(code, code)
    if team in TEAMS and year >= FIRST.get(team, 1920):
        return team
    return None


def rating(value):
    return max(60, min(99, round(value)))


def position(row, snap_position, stats):
    depth = row["depth_chart_position"]
    group = row["position"]
    if row.get("ngs_position") == "EDGE" or (
        depth == "OLB" and (snap_position == "EDGE" or 3 * amount(stats, "def_qb_hits") >= max(6, amount(stats, "def_tackles_solo")))
    ):
        return "EDGE"
    if depth == "E":
        return "EDGE" if group == "DL" else "WR"
    if depth == "OE":
        return "WR"
    return POSITIONS.get(depth) or snap_position or POSITIONS.get(group)


def position_value(position_name, stats, snap_share, games):
    """Season production and usage terms before applying the grade curve."""
    def stat(key):
        return amount(stats, key) / games

    if position_name == "QB":
        return (0.048 * stat("passing_yards") + 3.2 * stat("passing_tds") - 2.8 * stat("passing_interceptions")
                + 0.29 * stat("passing_epa") + 0.09 * stat("rushing_yards") + 3.8 * stat("rushing_tds")
                - 0.8 * stat("sacks_suffered"))
    if position_name == "RB":
        return 0.15 * stat("rushing_yards") + 0.10 * stat("receiving_yards") + 4 * (stat("rushing_tds") + stat("receiving_tds")) + 1.6 * snap_share
    if position_name in {"WR", "TE"}:
        yards_weight = 0.18 if position_name == "TE" else 0.14
        return yards_weight * stat("receiving_yards") + 5 * stat("receiving_tds") + 1.8 * snap_share
    if position_name in {"EDGE", "DT"}:
        return (4.5 * snap_share + 6 * stat("def_sacks") + 2.5 * stat("def_qb_hits")
                + 2 * stat("def_tackles_for_loss") + 2.5 * stat("def_fumbles_forced"))
    if position_name == "LB":
        return (5.5 * snap_share + 0.75 * stat("def_tackles_solo") + 2.5 * stat("def_tackles_for_loss")
                + 4 * stat("def_sacks") + 5 * stat("def_interceptions") + 3 * stat("def_pass_defended"))
    if position_name in {"CB", "S"}:
        tackle_weight = 0.3 if position_name == "S" else 0.12
        return (6 * snap_share + tackle_weight * stat("def_tackles_solo") + 7 * stat("def_interceptions")
                + 5 * stat("def_pass_defended") + 2 * stat("def_fumbles_forced"))
    return 14 * snap_share


def player_grade(entry, peers, year, all_pro):
    if year < 1999 or (year < 2012 and entry.position not in {"QB", "RB", "WR", "TE"}):
        return min(96, 64 + entry.career_bonus + entry.pedigree_bonus)
    value = max(0, entry.production)
    scale = PRODUCTION_SCALE[entry.position]
    # Compare each performance to its position that season. Preserve the size
    # of the production gap and earn the rank boost through real participation.
    percentile = bisect_left(peers, value) / len(peers) if peers else 0
    season_bonus = 5 * percentile ** 2 * min(1, entry.participation / 0.55)
    quality = 60 + 36 * (1 - math.exp(-value / scale)) + season_bonus
    earned = quality + entry.career_bonus * 0.26 + entry.pedigree_bonus
    if entry.historical and entry.participation >= 0.45:
        earned = max(earned, all_pro.get((year, norm(entry.name)), 0))
    return min(97, earned)


def current_player_grade(entry, grade, history, year, all_pro):
    participation = entry.participation
    if entry.position in {"T", "G", "C"}:
        # Snap share alone cannot distinguish an outstanding blocker from
        # an average full-time starter. Recent All-Pro recognition adds
        # quality evidence, fading if the player is no longer contributing.
        prior_honor = max(all_pro.get((year - 1, norm(entry.name)), 0),
                          all_pro.get((year - 2, norm(entry.name)), 0) - 1)
        grade += min(1, participation / 0.7) * max(0, prior_honor - 87) * 0.75
    recent = [(saved_grade, 0.58 ** (year - previous_year - 1))
              for previous_year, saved_grade in history if 1 <= year - previous_year <= 3]
    if not recent:
        return rating(grade)
    prior = sum(value * weight for value, weight in recent) / sum(weight for _, weight in recent)
    gap = year - history[-1][0] - 1
    prior = 76 + (prior - 76) * (0.82 ** gap)
    evidence = min(0.84, max(0.20, participation * 0.82))
    return rating(grade * evidence + prior * (1 - evidence))


def game_inputs(input_dir, season, week, model):
    team_games = defaultdict(list)
    coach_games = defaultdict(list)
    current_coaches = {}
    historical_league = defaultdict(list)
    opposition = defaultdict(list)
    for row in rows(input_dir / "fte-games.csv"):
        year = int(row["season"])
        if year >= 1999 or row["playoff"] != "0":
            continue
        for side, other in (("1", "2"), ("2", "1")):
            code = row["team" + side]
            # This source already uses modern names, including the Colts.
            team = "CHI" if code == "CHB" else ALIASES.get(code, code)
            scored, allowed = amount(row, "score" + side), amount(row, "score" + other)
            historical_league[year].append(allowed)
            if team in TEAMS:
                team_games[year, team].append((scored, allowed))
                rival = ALIASES.get(row["team" + other], row["team" + other])
                opposition[year, team].append(rival)

    for row in rows(input_dir / "historical-coach-results.csv"):
        year = int(row["Season"])
        if year >= 1999:
            continue
        team = franchise(row["Tm"], max(1999, year))
        if team is None:
            continue
        wins, ties, games = (amount(row, field) for field in ("Win", "Tie", "Total"))
        name = row["Coach"].strip()
        if name and games:
            coach_games[year, team, name].append((wins + ties * 0.5, games, amount(row, "PF") - amount(row, "PA")))

    for row in rows(input_dir / "games.csv"):
        year = int(row["season"])
        if not 1999 <= year <= season or row["game_type"] != "REG":
            continue
        game_week = int(row["week"])
        for side, other in (("home", "away"), ("away", "home")):
            team = franchise(row[side + "_team"], year)
            name = row[side + "_coach"].strip()
            if year == season and game_week <= week and name and team:
                if team not in current_coaches or game_week >= current_coaches[team][0]:
                    current_coaches[team] = (game_week, name)
            if not team or not row["home_score"] or (year == season and game_week >= week):
                continue
            scored, allowed = amount(row, side + "_score"), amount(row, other + "_score")
            team_games[year, team].append((scored, allowed))
            opposition[year, team].append(franchise(row[other + "_team"], year))
            historical_league[year].append(allowed)
            if name:
                coach_games[year, team, name].append((1 if scored > allowed else 0.5 if scored == allowed else 0, 1, scored - allowed))

    scoring_by_team = {key: statistics.mean(scored for scored, _ in results) for key, results in team_games.items()}
    averages = {year: statistics.mean(points) for year, points in historical_league.items()}
    adjusted_defense = defaultdict(dict)
    for (year, team), results in team_games.items():
        if len(results) < 5:
            continue
        expected = statistics.mean(scoring_by_team.get((year, rival), averages[year])
                                   for rival in opposition[year, team])
        expected = (expected + averages[year]) / 2
        adjusted_defense[year][team] = expected - statistics.mean(allowed for _, allowed in results)

    defenses = {}
    for year, units in adjusted_defense.items():
        spread = max(2.8, statistics.pstdev(units.values()))
        for team, delta in units.items():
            games = len(team_games[year, team])
            evidence = games / (games + (6 if year == season else 1))
            # Short schedules are noisier and should not set the top of the scale.
            evidence *= min(1, games / 12) if year != season else 1
            defenses[year, team] = min(97, rating(80 + 7.2 * delta / spread * evidence))
    for team, year, grade in BENCHMARKS["defensePeaks"]:
        assert (year, team) in defenses, (team, year)
        defenses[year, team] = max(defenses[year, team], grade)

    coaches = {}
    franchise_history = defaultdict(list)
    for (year, team, name), stats in sorted(coach_games.items()):
        wins, games, margin = map(sum, zip(*stats))
        history = franchise_history[team, norm(name)]
        nearby = [(w, g, m) for previous, w, g, m in history if year - previous <= 4]
        career_wins = sum(w for w, _, _ in nearby) + wins
        career_games = sum(g for _, g, _ in nearby) + games
        career_margin = sum(m for _, _, m in nearby) + margin
        season_form = (25 * (wins - games / 2) + 0.8 * margin) / (games + 8)
        sustained = (35 * (career_wins - career_games / 2) + 0.8 * career_margin) / (career_games + 12)
        coaches[year, team, name] = min(97, rating(79 + 0.55 * season_form + 0.45 * sustained))
        history.append((year, wins, games, margin))
    coaches.update({(year, team, name): score for team, cards in EARLY_COACHES.items() for name, year, score in cards})
    opponents = []
    for team, preseason in sorted(model.items()):
        results = team_games[season, team]
        margin = sum(scored - allowed for scored, allowed in results)
        prior = (preseason - 1500) / 15
        opponents.append(rating(79 + 1.05 * (margin + 6 * prior) / (len(results) + 6)))
    return team_games, defenses, coaches, current_coaches, opponents


def build(input_dir, season, week):
    model = {row["abbreviation"]: row["rating"] for row in json.loads(
        (ROOT / f"src/data/model_ratings_{season}.json").read_text())["teams"]}
    assert set(model) == set(TEAMS)
    team_games, defenses, coaches, current_coaches, opponents = game_inputs(input_dir, season, week, model)
    draft = list(rows(input_dir / "draft_picks.csv"))
    roster = {year: list(rows(input_dir / f"roster_{year}.csv")) for year in range(1920, season + 1)}
    by_gsis, by_birth = {}, defaultdict(set)
    for row in draft:
        if row["gsis_id"] and row["pfr_player_id"]:
            by_gsis[row["gsis_id"]] = row["pfr_player_id"]
    for group in roster.values():
        for row in group:
            if row["gsis_id"] and row["pfr_id"]:
                by_gsis.setdefault(row["gsis_id"], row["pfr_id"])
            key = norm(row["full_name"]), row["birth_date"]
            identity = row["pfr_id"] or by_gsis.get(row["gsis_id"]) or row["gsis_id"]
            if identity and key[1]:
                by_birth[key].add(identity)

    def identity(row):
        name_key = norm(row["full_name"]), row["birth_date"]
        alias = by_birth[name_key]
        return row["pfr_id"] or by_gsis.get(row["gsis_id"]) or (
            next(iter(alias)) if len(alias) == 1 else row["gsis_id"] or "-".join(name_key)
        )

    draft_info = {}
    for row in draft:
        key = row["pfr_player_id"] or by_gsis.get(row["gsis_id"]) or row["gsis_id"]
        if key:
            draft_info[key] = row

    exclusions = json.loads((ROOT / "src/data/draft-duel-exclusions.json").read_text())["players"]
    excluded = {by_gsis.get(entry["id"], entry["id"]) for entry in exclusions}
    stints = defaultdict(set)
    teams_by_year = defaultdict(set)
    latest = {}
    for year, group in roster.items():
        for row in group:
            team = franchise(row["team"], year)
            if not team or not row["full_name"]:
                continue
            key = identity(row)
            if row["status"] == "ACT":
                stints[key, team].add(year)
                teams_by_year[key, year].add(team)
            if year == season and amount(row, "week") <= week:
                rank = (amount(row, "week"), row["status"] in ACTIVE)
                seen = latest.get(key)
                if seen is None or rank >= seen[0]:
                    latest[key] = rank, team, row

    current = defaultdict(list)
    all_time = {}
    grades = defaultdict(list)
    all_pro = {(int(year), norm(name)): grade for year, selections in BENCHMARKS["allPro"].items()
               for tier, grade in (("first", 94), ("second", 91)) for name in selections[tier]}
    peak_years = {}
    for year, group in roster.items():
        stats = {}
        if year >= 1999:
            for row in rows(input_dir / f"stats_player_reg_{year}.csv"):
                stats[by_gsis.get(row["player_id"], row["player_id"])] = row
        usage = defaultdict(lambda: [0.0, Counter()])
        if year >= 2012:
            for row in rows(input_dir / f"snap_counts_{year}.csv"):
                if row["game_type"] != "REG" or (year == season and amount(row, "week") >= week):
                    continue
                team = franchise(row["team"], year)
                if not team or not row["pfr_player_id"]:
                    continue
                snaps = max(amount(row, "offense_pct"), amount(row, "defense_pct"))
                if snaps:
                    info = usage[row["pfr_player_id"], team]
                    info[0] += snaps
                    snap_position = POSITIONS.get(row["position"])
                    if snap_position:
                        info[1][snap_position] += snaps

        entries = {}
        for row in group:
            team = franchise(row["team"], year)
            if not team or not row["full_name"]:
                continue
            key = identity(row)
            if key in excluded:
                continue
            current_row = latest.get(key)
            on_current_roster = year == season and current_row is not None and current_row[2] is row and row["status"] in ACTIVE
            player_stats = stats.get(key, {})
            # Season totals describe the entire year. Only score them under
            # one franchise when the player did not move that season.
            stat_team = franchise(player_stats.get("recent_team", ""), year)
            if stat_team != team or len(teams_by_year[key, year]) > 1:
                player_stats = {}
            snaps, roles = usage.get((key, team), (0, Counter()))
            games = max(1, len(team_games.get((year, team), ())))
            snap_share = min(1, snaps / games)
            active = row["status"] == "ACT"
            played = snaps > 0 or amount(player_stats, "games") > 0
            if active or played:
                peak_years[norm(row["full_name"]), team, year] = key
            role = position(row, roles.most_common(1)[0][0] if roles else None, player_stats)
            if not role:
                continue
            if not on_current_roster and not played and not (active and (year < 2012 or not row["pfr_id"])):
                continue

            honors = draft_info.get(key, {})
            years = len(stints[key, team])
            accolades = (1.7 * amount(honors, "allpro") + 0.70 * amount(honors, "probowls")
                         + 0.12 * amount(honors, "car_av") + (4 if honors.get("hof") == "TRUE" else 0))
            tenure = math.sqrt(min(years, 8) / 8)
            birth_year = int(row["birth_date"][:4]) if row["birth_date"][:4].isdigit() else year - 27
            age_factor = max(0.45, 1 - abs(year - birth_year - 28) * 0.051)
            career_bonus = 1.4 * math.sqrt(years) + min(28, accolades) * tenure * age_factor
            pedigree = amount(honors, "pick") or amount(row, "draft_number")
            prospect = (max(0, 3 - math.log2(pedigree + 1) * 0.43)
                        if pedigree and year <= birth_year + 25 else 0)
            production = position_value(role, player_stats, snap_share, games)
            participation = min(1, max(snap_share, amount(player_stats, "games") / games))
            historical = played or (active and (year < 2012 or not row["pfr_id"]))
            entry_key = key, team
            candidate = PlayerSeason(key, row["full_name"], team, role, production, career_bonus,
                                     prospect, participation, historical, on_current_roster)
            existing = entries.get(entry_key)
            if not existing or on_current_roster or (not existing.current and production > existing.production):
                entries[entry_key] = candidate

        by_position = defaultdict(list)
        for entry in entries.values():
            if entry.historical and entry.production > 0 and entry.participation >= 0.30:
                by_position[entry.position].append(entry.production)
        for sample in by_position.values():
            sample.sort()
        rated = {}
        for entry_key, entry in entries.items():
            grade = player_grade(entry, by_position[entry.position], year, all_pro)
            history_key = entry.key, entry.position
            if entry.current:
                current_grade = current_player_grade(entry, grade, grades[history_key], year, all_pro)
                current[entry.team].append((entry.key, entry.name, entry.position, year, current_grade))
            if entry.historical:
                card = (entry.key, entry.name, entry.position, year, rating(grade))
                existing = all_time.get(entry_key)
                if existing is None or (card[4], year) > (existing[4], existing[3]):
                    all_time[entry_key] = card
                # Active-only records without stats should not erase a recent
                # observed season when grading Current mode.
                if entry.participation > 0:
                    rated[history_key] = max(rated.get(history_key, 0), grade)
        for history_key, grade in rated.items():
            grades[history_key].append((year, grade))

    for name, team, year, position_name, grade in BENCHMARKS["playerPeaks"]:
        roster_name = BENCHMARKS["rosterNames"].get(name, name)
        key = peak_years.get((norm(roster_name), team, year))
        assert key is not None and key not in excluded, (name, team, year)
        # A benchmark can also correct historical two-way position labels.
        all_time[key, team] = (key, name, position_name, year, grade)

    historical = defaultdict(list)
    for (_, team), card in all_time.items():
        historical[team].append(card)
    peak_coaches = {}
    for (year, team), grade in defenses.items():
        card = (f"def-{team}", f"{TEAMS[team]} Defense", "DEF", year, grade)
        historical[team].append(card)
        if year == season:
            current[team].append(card)
    for (year, team, name), grade in coaches.items():
        key = f"hc-{norm(name)}"
        card = (key, name, "HC", year, grade)
        best = peak_coaches.get((team, key))
        if best is None or (grade, year) > (best[4], best[3]):
            peak_coaches[team, key] = card
    for name, team, year, grade in BENCHMARKS["coachPeaks"]:
        key = f"hc-{norm(name)}"
        assert (team, key) in peak_coaches and (year, team, name) in coaches, (name, team, year)
        peak_coaches[team, key] = (key, name, "HC", year, grade)
    for (team, _), card in peak_coaches.items():
        historical[team].append(card)
    for team, (_, name) in current_coaches.items():
        # An incoming coach may have no games for the current franchise yet.
        recent = sorted((year, grade) for (year, _, coach), grade in coaches.items()
                        if norm(coach) == norm(name) and 0 < season - year <= 4)[-3:]
        prior = statistics.mean(grade for _, grade in recent) if recent else 79
        grade = coaches.get((season, team, name), prior)
        current[team].append((f"hc-{norm(name)}", name, "HC", season, rating(0.58 * grade + 0.42 * prior)))

    legacy_opponents = []
    for team in sorted(TEAMS):
        # Best full historical seasons by scoring margin per game.
        best = []
        for (year, franchise_code), results in team_games.items():
            if franchise_code != team or len(results) < 10 or year == season:
                continue
            average = statistics.mean(scored - allowed for scored, allowed in results)
            best.append(average)
        # Three seasons temper one extraordinary year and keep the 32 matchups distinct.
        benchmark = statistics.mean(sorted(best, reverse=True)[:3])
        legacy_opponents.append(rating(77 + benchmark * 1.1))

    output = ROOT / "public/perfect-season"
    for era, card_pool in (("current", current), ("all-time", historical)):
        assert set(card_pool) == set(TEAMS)
        for team, cards in card_pool.items():
            coverage = Counter(card[2] for card in cards)
            assert all(coverage[pos] for pos in ("QB", "RB", "WR", "TE", "DEF", "HC")), (era, team, coverage)
            assert any(coverage[pos] for pos in DEFENSIVE), (era, team, coverage)
        cards = {team: sorted(cards, key=lambda card: (-card[4], card[1], -card[3]))
                 for team, cards in sorted(card_pool.items())}
        schedule_pool = opponents if era == "current" else legacy_opponents
        data = {"season": season, "throughWeek": week, "cards": cards, "opponents": schedule_pool}
        (output / f"{era}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
        print(era, sum(map(len, cards.values())), "cards; opponents:", min(schedule_pool), "to", max(schedule_pool))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    parser.add_argument("--season", required=True, type=int)
    parser.add_argument("--week", required=True, type=int)
    args = parser.parse_args()
    build(args.inputs, args.season, args.week)
