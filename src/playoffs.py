"""Playoff predictor: simulate the remaining bracket from the real seeds + any results so far.

Used once the regular season is over (main.py covers the regular season). Reads the
live winners bracket from Sleeper, so it can be re-run after each playoff round:
rounds that are already decided are locked in, and only the rest are simulated.

Team projections reuse the regular-season engine as-is (strength.py lineups, team
calibration ratio, historical.py lineup volatility); calibration also folds in any
playoff weeks already played.

Usage:
    python3 playoffs.py [--sims 10000] [--league-id 1392633709420646400]
    python3 build_playoff_dashboard.py
"""
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

import sleeper_api as api
import league as league_mod
import strength
import historical
from main import slot_requirements_from_roster_positions, DEFAULT_LEAGUE_ID

OUT_DIR = Path(__file__).resolve().parent.parent / "output"
OUT_DIR.mkdir(exist_ok=True)

ROUND_NAMES = {1: "Quarterfinals", 2: "Semifinals", 3: "Championship"}
SKILL_POSITIONS = ("QB", "RB", "WR", "TE")


def get_winners_bracket(league_id: str):
    return api._cached(
        api.DATA_DIR / f"winners_bracket_{league_id}.json",
        lambda: api._get(f"{api.BASE}/league/{league_id}/winners_bracket"),
        max_age_seconds=0,
    )


def seed_order(teams: dict) -> list:
    """Regular-season standings, wins desc then points desc (Sleeper's default)."""
    return sorted(teams, key=lambda rid: (-(teams[rid].wins + 0.5 * teams[rid].ties), -teams[rid].fpts))


def win_prob(m1, s1, m2, s2) -> float:
    z = (m1 - m2) / math.sqrt(s1 ** 2 + s2 ** 2)
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def live_adjust(league_id, season, week, seeds, teams, league, slot_req, stream_ceilings,
                means, stds, calib, week_points, position_lookup, players_db, std_model):
    """Once any NFL game of the current week has kicked off, replace each playoff
    team's pre-week projection for that week with:

      locked:    starters (as actually set in Sleeper) whose NFL game is final --
                 their real points
      in-game:   starters whose game is in progress -- points so far plus half
                 their remaining projection (rough; best run between game windows)
      remaining: every other lineup slot, filled with the best available rostered
                 player whose game hasn't started -- the same optimal-lineup
                 logic as pre-week, since managers can still swap them in

    Volatility shrinks to only the players still to play: the team's full-lineup
    std (same blend as pre-week) is scaled by the share of lineup std those
    players carry. Before any game kicks off this reproduces the pre-week number,
    so it returns None and leaves projections untouched. Mutates means/stds.
    """
    games = [g for g in api.get_nfl_schedule(season) if g["week"] == week]
    status = {}
    for g in games:
        status[g["home"]] = status[g["away"]] = g["status"]
    n_final = sum(g["status"] == "complete" for g in games)
    n_started = sum(g["status"] != "pre_game" for g in games)
    if not games or n_started == 0:
        return None
    n_live = n_started - n_final
    if n_live:
        print(f"NOTE: {n_live} game(s) in progress -- those players get a rough half-remaining "
              f"estimate. Most accurate when run between game windows.")

    def game_status(pid):
        return status.get((players_db.get(pid) or {}).get("team"))   # None = bye / FA

    slots = [s for s in league["roster_positions"] if s not in ("BN", "IR", "TAXI")]
    by_rid = {m["roster_id"]: m for m in api.get_matchups(league_id, week, fresh=True)}
    summary = {"week": week, "games_final": n_final, "games_live": n_live,
               "games_total": len(games), "teams": {}}
    for rid in seeds:
        m = by_rid.get(rid)
        if not m:
            continue
        ratio, std_weight, own_std = calib[rid]
        starters = m.get("starters") or []
        spts = m.get("starters_points") or []
        locked, live_mean, open_req = 0.0, 0.0, {}
        used, started_picks, live_picks = set(), [], []
        for i, slot in enumerate(slots):
            pid = starters[i] if i < len(starters) else None
            pts = (spts[i] if i < len(spts) else 0.0) or 0.0
            st = game_status(pid) if pid and pid != "0" else None
            # Only kicked-off games lock a slot; empty slots and bye-week starters
            # stay open (the manager can still swap someone in).
            if st is not None and st != "pre_game":
                pos = position_lookup.get(pid)
                used.add(pid)
                locked += pts
                if pos:
                    started_picks.append((pos, pid))
                if st != "complete":                       # in progress
                    proj = (week_points[week].get(pid) or 0.0) * ratio
                    live_mean += max(proj - pts, 0.0) * 0.5
                    if pos:
                        live_picks.append((pos, pid))
            else:
                open_req[slot] = open_req.get(slot, 0) + 1

        # Open slots: best lineup from rostered players whose game hasn't started.
        pool = [p for p in teams[rid].players if p not in used and game_status(p) == "pre_game"]
        base, open_picks = strength.best_lineup_points(pool, week_points[week], position_lookup,
                                                       open_req, stream_ceilings)
        open_mean = base * ratio

        full_picks = started_picks + open_picks
        left_picks = live_picks + open_picks
        full_roster_std = historical.lineup_std_from_picks(full_picks, std_model, players_db, season)
        left_roster_std = historical.lineup_std_from_picks(left_picks, std_model, players_db, season)
        full = std_weight * own_std + (1 - std_weight) * full_roster_std if own_std is not None else full_roster_std
        full = max(full, 8.0)
        share = left_roster_std / full_roster_std if full_roster_std > 0 else 0.0
        means[rid][week] = locked + live_mean + open_mean
        stds[rid][week] = max(full * share, 0.01)          # ~0 once everyone has played
        summary["teams"][str(rid)] = {"scored": round(locked, 1), "left": len(left_picks)}
    print(f"Live week {week}: {n_final}/{len(games)} NFL games final -- points scored so far are locked in.")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--league-id", default=DEFAULT_LEAGUE_ID)
    ap.add_argument("--sims", type=int, default=10000)
    args = ap.parse_args()

    league, teams = league_mod.load_league(args.league_id, fresh=True)
    nfl_state = api.get_nfl_state()
    season = league["season"]
    reg_weeks = league["settings"]["playoff_week_start"] - 1
    playoff_teams = league["settings"]["playoff_teams"]
    if playoff_teams != 6:
        raise SystemExit(f"playoffs.py models the 6-team bye + reseed bracket; league has {playoff_teams}.")
    playoff_weeks = [reg_weeks + r for r in (1, 2, 3)]
    current_week = nfl_state["week"] if nfl_state.get("season") == season else reg_weeks + 1

    league_mod.load_schedule_and_results(args.league_id, teams, reg_weeks, reg_weeks + 1)
    # Playoff weeks already played count toward calibration too -- every roster
    # still scores in those weeks (byes and consolation included), so record all.
    played_playoff = [w for w in playoff_weeks if w < current_week]
    for w in played_playoff:
        for m in api.get_matchups(args.league_id, w, fresh=True):
            if m["roster_id"] in teams and m.get("points"):
                teams[m["roster_id"]].weekly_scores[w] = m["points"]

    order = seed_order(teams)
    seeds = order[:playoff_teams]                     # seeds[0] = 1 seed
    seed_of = {rid: i + 1 for i, rid in enumerate(seeds)}

    bracket = get_winners_bracket(args.league_id)
    by_m = {b["m"]: b for b in bracket}
    r1 = sorted([b for b in bracket if b["r"] == 1], key=lambda b: b["m"])
    bracket_teams = {t for b in r1 for t in (b["t1"], b["t2"])} | {
        b["t1"] for b in bracket if b["r"] == 2 and b.get("p") is None and b["t1"]}
    if bracket_teams != set(seeds):
        print(f"WARNING: Sleeper bracket teams {sorted(bracket_teams)} != computed top-6 {sorted(seeds)}")
    r2 = [b for b in bracket if b["r"] == 2 and b.get("p") is None]
    final = next((b for b in bracket if b["r"] == 3 and b.get("p") == 1), None)

    # ---- Team projections (same engine as main.py) ----
    slot_req = slot_requirements_from_roster_positions(league["roster_positions"])
    players_db = api.get_all_players()
    position_lookup = strength.build_position_lookup(players_db)
    scoring = league["scoring_settings"]
    std_model = historical.build_std_model(season, scoring, position_lookup, players_db)

    played_weeks = list(range(1, reg_weeks + 1)) + played_playoff
    future_weeks = [w for w in playoff_weeks if w >= current_week] or playoff_weeks[-1:]
    print(f"Pulling projections for weeks {played_weeks + future_weeks} ...")
    week_points = strength.project_all_weeks(season, sorted(set(played_weeks + future_weeks)), scoring)

    all_rostered = strength.rostered_player_ids(teams)
    candidate_ids = {pos: strength.position_id_list(position_lookup, pos) for pos in strength.STREAMABLE_POSITIONS}
    stream = {
        w: {pos: strength.streaming_ceiling(week_points[w], candidate_ids[pos], all_rostered)
            for pos in strength.STREAMABLE_POSITIONS}
        for w in future_weeks
    }

    means, stds, roster_detail, calib = {}, {}, {}, {}
    for rid in seeds:
        team = teams[rid]
        retro = {w: strength.team_week_projection(team.players, week_points[w], position_lookup, slot_req)
                 for w in played_weeks}
        ratio, std_weight, own_std = strength.calibrate_team_ratio(team, retro)
        calib[rid] = (ratio, std_weight, own_std)
        means[rid], stds[rid], started = {}, {}, {}
        for w in future_weeks:
            base, picks = strength.team_week_lineup(team.players, week_points[w], position_lookup,
                                                    slot_req, stream_ceilings=stream[w])
            means[rid][w] = base * ratio
            started[w] = {pid for _p, pid in picks if pid is not None}
            roster_std = historical.lineup_std_from_picks(picks, std_model, players_db, season)
            s = std_weight * own_std + (1 - std_weight) * roster_std if own_std is not None else roster_std
            stds[rid][w] = max(s, 8.0)

        players = []
        for pid in team.players:
            pos = position_lookup.get(pid)
            if pos not in SKILL_POSITIONS:
                continue
            p = players_db.get(pid, {})
            name = p.get("full_name") or f"{p.get('first_name', '')} {p.get('last_name', '')}".strip() or pid
            weekly = {w: (round(week_points[w][pid] * ratio, 1) if week_points[w].get(pid) is not None else None)
                      for w in future_weeks}
            players.append({
                "name": name, "pos": pos, "nfl_team": p.get("team") or "", "weekly": weekly,
                "ros_total": round(sum(v for v in weekly.values() if v is not None), 1),
                "started_weeks": [w for w in future_weeks if pid in started[w]],
            })
        pos_rank = {"QB": 0, "RB": 1, "WR": 2, "TE": 3}
        players.sort(key=lambda r: (pos_rank[r["pos"]], -r["ros_total"]))
        roster_detail[rid] = {"team": team.team_name, "players": players}

    # ---- Mid-week update: lock in points already scored this week ----
    live = None
    if current_week in future_weeks:
        live = live_adjust(args.league_id, season, current_week, seeds, teams, league, slot_req,
                           stream[current_week], means, stds, calib,
                           week_points, position_lookup, players_db, std_model)

    # ---- Simulate the remaining bracket ----
    rng = np.random.default_rng(42)
    w1, w2, w3 = playoff_weeks

    def play(a, b, week, known_winner):
        if known_winner:
            return known_winner
        sa = rng.normal(means[a][week], stds[a][week])
        sb = rng.normal(means[b][week], stds[b][week])
        return a if sa >= sb else b

    r1_known = {frozenset((b["t1"], b["t2"])): b["w"] for b in r1}
    r2_known = {frozenset((b["t1"], b["t2"])): b["w"] for b in r2 if b["t1"] and b["t2"]}
    final_known = final["w"] if final else None

    semis = {rid: 0 for rid in seeds}
    finals = {rid: 0 for rid in seeds}
    champs = {rid: 0 for rid in seeds}
    n = args.sims
    for _ in range(n):
        alive = seeds[:2] + [play(b["t1"], b["t2"], w1, b["w"]) for b in r1]
        alive.sort(key=seed_of.get)                  # reseed
        for t in alive:
            semis[t] += 1
        pairs = [(alive[0], alive[3]), (alive[1], alive[2])]
        fin = [play(a, b, w2, r2_known.get(frozenset((a, b)))) for a, b in pairs]
        for t in fin:
            finals[t] += 1
        champs[play(fin[0], fin[1], w3, final_known)] += 1

    # ---- Current round's matchups, for the head-to-head cards ----
    if not all(b["w"] for b in r1):
        cur_round, cur_pairs = 1, [(b["t1"], b["t2"], b["w"]) for b in r1]
    elif not all(b["w"] for b in r2) or len(r2_known) < 2:
        cur_round = 2
        cur_pairs = [(b["t1"], b["t2"], b["w"]) for b in r2 if b["t1"] and b["t2"]]
    elif final and not final["w"]:
        cur_round, cur_pairs = 3, [(final["t1"], final["t2"], None)]
    else:
        cur_round, cur_pairs = 4, []                  # season over
    cur_week = reg_weeks + min(cur_round, 3)

    matchups = []
    for a, b, w in cur_pairs:
        a, b = sorted((a, b), key=seed_of.get)
        entry = {"round": cur_round, "week": cur_week,
                 "teams": [a, b], "winner": w}
        if cur_week in means[a] and not w:
            entry["proj"] = [round(means[a][cur_week], 1), round(means[b][cur_week], 1)]
            entry["win_pct"] = round(100 * win_prob(means[a][cur_week], stds[a][cur_week],
                                                    means[b][cur_week], stds[b][cur_week]), 1)
        matchups.append(entry)
    matchups.sort(key=lambda e: seed_of[e["teams"][0]])

    rows = []
    for rid in seeds:
        t = teams[rid]
        rows.append({
            "roster_id": rid, "seed": seed_of[rid], "team": t.team_name,
            "record": f"{t.wins}-{t.losses}" + (f"-{t.ties}" if t.ties else ""),
            "pts": round(t.fpts, 1), "bye": seed_of[rid] <= 2,
            "semis_pct": round(100 * semis[rid] / n, 1),
            "final_pct": round(100 * finals[rid] / n, 1),
            "champ_pct": round(100 * champs[rid] / n, 1),
            "proj_by_week": {w: round(means[rid][w], 1) for w in future_weeks},
        })

    print(f"\n{ROUND_NAMES.get(cur_round, 'Season complete')} (week {cur_week})")
    print(f"{'Seed':<5}{'Team':<22}{'Record':<8}{'Semis%':>8}{'Final%':>8}{'Champ%':>8}")
    for r in rows:
        print(f"{r['seed']:<5}{r['team']:<22}{r['record']:<8}{r['semis_pct']:>8}{r['final_pct']:>8}{r['champ_pct']:>8}")

    out = {
        "league_name": league["name"], "season": season, "n_sims": n,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "playoff_weeks": playoff_weeks, "current_round": cur_round,
        "round_name": ROUND_NAMES.get(cur_round, "Season complete"),
        "teams": rows, "matchups": matchups, "live": live,
        # Raw inputs for the page's interactive "pick a winner" bracket, which
        # recomputes the round odds client-side (exact enumeration, same normal model).
        "model": {str(rid): {str(w): [round(means[rid][w], 2), round(stds[rid][w], 2)] for w in future_weeks}
                  for rid in seeds},
        "bracket": {
            "r1": [[b["t1"], b["t2"], b["w"]] for b in r1],
            "r2": [[b["t1"], b["t2"], b["w"]] for b in r2 if b["t1"] and b["t2"]],
            "final": [final["t1"], final["t2"], final["w"]] if final and final["t1"] and final["t2"] else None,
        },
        "roster_detail": {"weeks": future_weeks, "teams": {str(k): v for k, v in roster_detail.items()}},
    }
    path = OUT_DIR / f"playoff_sim_{args.league_id}.json"
    with open(path, "w") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved: {path}")


if __name__ == "__main__":
    main()
