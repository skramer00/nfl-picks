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
from collections import Counter, defaultdict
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
# Initial editorial adjustments for notable players whom the oldest stats
# feeds do not score well. These apply only to the specified franchise.
PEAKS = {
    ("Sammy Baugh", "WSH"): (1945, 99), ("Don Hutson", "GB"): (1942, 99),
    ("Otto Graham", "CLE"): (1953, 99), ("Jim Brown", "CLE"): (1963, 99),
    ("Johnny Unitas", "IND"): (1959, 99), ("John Unitas", "IND"): (1959, 99),
    ("Gale Sayers", "CHI"): (1966, 98), ("Dick Butkus", "CHI"): (1970, 99),
    ("Deacon Jones", "LAR"): (1967, 99), ("Merlin Olsen", "LAR"): (1966, 98),
    ("Ray Nitschke", "GB"): (1966, 97), ("Bart Starr", "GB"): (1966, 96),
    ("Fran Tarkenton", "MIN"): (1975, 97), ("Fran Tarkenton", "NYG"): (1967, 92),
    ("Joe Greene", "PIT"): (1974, 99), ("Walter Payton", "CHI"): (1977, 99),
    ("Joe Montana", "SF"): (1989, 99), ("Joe Montana", "KC"): (1993, 91),
    ("Jerry Rice", "SF"): (1995, 99), ("Jerry Rice", "LV"): (2002, 91),
    ("Lawrence Taylor", "NYG"): (1986, 99), ("Reggie White", "PHI"): (1987, 99),
    ("Reggie White", "GB"): (1998, 97), ("Anthony Munoz", "CIN"): (1988, 99),
    ("Barry Sanders", "DET"): (1997, 99), ("Emmitt Smith", "DAL"): (1995, 99),
    ("Peyton Manning", "IND"): (2004, 99), ("Peyton Manning", "DEN"): (2013, 99),
    ("Tom Brady", "NE"): (2007, 99), ("Tom Brady", "TB"): (2021, 97),
    ("LaDainian Tomlinson", "LAC"): (2006, 99), ("Aaron Donald", "LAR"): (2018, 99),
    ("Ray Lewis", "BAL"): (2000, 99), ("Ed Reed", "BAL"): (2004, 99),
}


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
        return 0.05 * stat("passing_yards") + 2.75 * stat("passing_tds") - 2.5 * stat("passing_interceptions") + 0.11 * stat("passing_epa") + 0.07 * stat("rushing_yards")
    if position_name == "RB":
        return 0.15 * stat("rushing_yards") + 0.10 * stat("receiving_yards") + 4 * (stat("rushing_tds") + stat("receiving_tds")) + 1.6 * snap_share
    if position_name in {"WR", "TE"}:
        yards_weight = 0.18 if position_name == "TE" else 0.14
        return yards_weight * stat("receiving_yards") + 5 * stat("receiving_tds") + 1.8 * snap_share
    if position_name in DEFENSIVE:
        return (8 * snap_share + 0.6 * stat("def_tackles_solo") + 4 * stat("def_sacks")
                + 5 * stat("def_interceptions") + 1.7 * stat("def_pass_defended")
                + 2 * stat("def_fumbles_forced") + 1.5 * stat("def_tackles_for_loss"))
    return 14 * snap_share


def game_inputs(input_dir, season, week, model):
    team_games = defaultdict(list)
    coach_games = defaultdict(list)
    current_coaches = {}
    historical_league = defaultdict(list)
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

    for row in rows(input_dir / "historical-coach-results.csv"):
        year = int(row["Season"])
        if year >= 1999:
            continue
        team = franchise(row["Tm"], max(1999, year))
        if team is None:
            continue
        wins, losses, ties, games = (amount(row, field) for field in ("Win", "Loss", "Tie", "Total"))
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
            historical_league[year].append(allowed)
            if name:
                coach_games[year, team, name].append((1 if scored > allowed else 0.5 if scored == allowed else 0, 1, scored - allowed))

    defenses = {}
    for (year, team), results in team_games.items():
        if len(results) < 5:
            continue
        average = statistics.mean(historical_league[year])
        spread = max(2.8, statistics.pstdev(statistics.mean(y for _, y in results) for (yr, _), results in team_games.items() if yr == year))
        delta = average - statistics.mean(allowed for _, allowed in results)
        defenses[year, team] = rating(81 + 7 * (delta / spread) * len(results) / (len(results) + (4 if year == season else 1)))

    coaches = {}
    for (year, team, name), stats in coach_games.items():
        wins, games, margin = map(sum, zip(*stats))
        coaches[year, team, name] = rating(79 + 38 * (wins - games / 2) / (games + 5) + 1.10 * margin / (games + 5))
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

        rated = {}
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
            role = position(row, roles.most_common(1)[0][0] if roles else None, player_stats)
            if not role:
                continue
            active = row["status"] == "ACT"
            played = snaps > 0 or amount(player_stats, "games") > 0
            if not on_current_roster and not played and not (active and (year < 2012 or not row["pfr_id"])):
                continue

            honors = draft_info.get(key, {})
            years = len(stints[key, team])
            career = min(18, 1.2 * amount(honors, "allpro") + 0.65 * amount(honors, "probowls") + 0.095 * amount(honors, "car_av") + (3 if honors.get("hof") == "TRUE" else 0))
            tenure = math.sqrt(min(years, 8) / 8)
            birth_year = int(row["birth_date"][:4]) if row["birth_date"][:4].isdigit() else year - 27
            age_factor = max(0.30, 1 - abs(year - birth_year - 28) * 0.065)
            pedigree = amount(honors, "pick") or amount(row, "draft_number")
            prospect = max(0, 4.5 - math.log2(pedigree + 1) * 0.48) if pedigree else 0
            production = position_value(role, player_stats, snap_share, games)
            # Multi-season honors are a modest prior for modern players and a
            # larger input when game participation is unavailable historically.
            if year < 1999 or (year < 2012 and role not in {"QB", "RB", "WR", "TE"}):
                base = 66 + 1.45 * math.sqrt(max(0, years)) + 1.32 * career * tenure * age_factor + prospect
            else:
                scale = {"QB": 21, "RB": 17, "WR": 15, "TE": 14, "T": 14, "G": 14, "C": 14}.get(role, 11)
                base = 63 + 34 * (1 - math.exp(-max(0, production) / scale)) + 0.44 * career * tenure * age_factor + prospect
            previous = grades[key, role][-2:]
            if on_current_roster and previous:
                recent = sum(previous) / len(previous)
                evidence = min(0.82, max(0.20, snap_share * 0.95, amount(player_stats, "games") / games * 0.68))
                base = base * evidence + recent * (1 - evidence)
            if on_current_roster:
                current[team].append((key, row["full_name"], role, year, rating(base)))
            if played or (active and (year < 2012 or not row["pfr_id"])):
                name = row["full_name"]
                override = PEAKS.get((name, team))
                if override and override[0] == year:
                    base = override[1]
                card = (key, name, role, year, rating(base))
                existing = all_time.get((key, team))
                if existing is None or (card[4], year) > (existing[4], existing[3]):
                    all_time[key, team] = card
                previous_in_year = rated.get((key, role), 0)
                rated[key, role] = max(previous_in_year, base)
        for key_role, grade in rated.items():
            grades[key_role].append(grade)

    historical = defaultdict(list)
    for (_, team), card in all_time.items():
        key, name, role, year, grade = card
        if (name, team) in PEAKS and PEAKS[name, team][1] >= grade and PEAKS[name, team][0] in stints[key, team]:
            year, grade = PEAKS[name, team]
        historical[team].append((key, name, role, year, grade))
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
    for (team, _), card in peak_coaches.items():
        historical[team].append(card)
    for team, (_, name) in current_coaches.items():
        # An incoming coach may have no games for the current franchise yet.
        recent = sorted((year, grade) for (year, _, coach), grade in coaches.items() if coach == name and year < season)[-3:]
        prior = statistics.mean(grade for _, grade in recent) if recent else 79
        grade = coaches.get((season, team, name), prior)
        current[team].append((f"hc-{norm(name)}", name, "HC", season, rating(0.7 * grade + 0.3 * prior)))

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
