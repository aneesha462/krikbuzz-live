"""A delivery is an event. The scorecard is the result of applying events in order."""
import random

TEAMS = {
    "India": ["Yashasvi Jaiswal", "Shubman Gill", "Suryakumar Yadav", "Tilak Varma",
              "Sanju Samson", "Hardik Pandya", "Rinku Singh", "Axar Patel",
              "Kuldeep Yadav", "Jasprit Bumrah", "Arshdeep Singh"],
    "Australia": ["Travis Head", "Mitchell Marsh", "Josh Inglis", "Glenn Maxwell",
                  "Tim David", "Marcus Stoinis", "Matthew Wade", "Pat Cummins",
                  "Mitchell Starc", "Adam Zampa", "Josh Hazlewood"],
}
BUCKETS = ("0-5", "6-10", "11+")
MAX_OVERS = 20
OUTCOMES = ("0", "1", "2", "3", "4", "6", "W", "Wd", "Nb")
WEIGHTS = (29, 35, 9, 1, 12, 5, 5, 3, 1)


def bucket(runs):
    return BUCKETS[0 if runs <= 5 else 1 if runs <= 10 else 2]


def points(pick, total):
    distance = abs(BUCKETS.index(pick) - BUCKETS.index(bucket(total)))
    return (10, 3, 0)[distance]


def overs(legal):
    return f"{legal // 6}.{legal % 6}"


def new_card(team):
    other = next(name for name in TEAMS if name != team)
    return dict(team=team, bowling=other, runs=0, wickets=0, legalBalls=0, extras=0,
                runRate=0.0, overs="0.0", ends=[0, 1], thisOver=[], overRuns=0,
                batters=[dict(name=n, runs=0, balls=0, fours=0, sixes=0, out=None)
                         for n in TEAMS[team]],
                bowlers=[dict(name=TEAMS[other][i], runs=0, balls=0, wickets=0)
                         for i in [9, 10, 7, 8, 5]], summary=None, done=False)


def new_game(game_id=1, seq=0):
    return dict(id="demo", gameId=game_id, seq=seq, innings=1,
                cards=[new_card("India")], target=None, result=None, lastAt=0)


def next_pick(state):
    """Overs are one-based. The first attempted delivery locks an over, even a wide."""
    card = state["cards"][-1]
    game, innings = state["gameId"], state["innings"]
    if card["done"]:
        over = 1
        innings += 1
    elif not card["thisOver"]:
        over = 1
    else:
        over = card["thisOver"][-1]["over"] + 1
        if over > MAX_OVERS:
            over = 1
            innings += 1
    if innings > 2:
        game, innings = game + 1, 1
    return dict(gameId=game, innings=innings, over=over)


def advance(state, ts, outcome=None):
    """Apply one delivery in place. Only the simulator chooses its outcome."""
    if state["result"]:
        fresh = new_game(state["gameId"] + 1, state["seq"])
        state.update(fresh)
    elif state["cards"][-1]["done"]:
        state["innings"] = 2
        state["cards"].append(new_card("Australia"))

    card = state["cards"][-1]
    over_index, legal_in_over = divmod(card["legalBalls"], 6)
    if card["thisOver"] and card["thisOver"][-1]["over"] != over_index + 1:
        card.update(thisOver=[], overRuns=0)

    if outcome is None:
        outcome = random.choices(OUTCOMES, WEIGHTS)[0]
        # Our no-ball only awards an extra. The next legal ball is a free hit.
        if state.get("freeHit") and outcome == "W":
            outcome = "0"
    legal = outcome not in ("Wd", "Nb")
    wicket = outcome == "W"
    bat_runs = int(outcome) if outcome.isdigit() else 0
    runs = bat_runs + int(not legal)
    bowler = card["bowlers"][over_index % 5]
    batter = card["batters"][card["ends"][0]]
    bowler["runs"] += runs
    bowler["balls"] += int(legal)
    batter["runs"] += bat_runs
    batter["balls"] += int(legal)
    batter["fours"] += int(bat_runs == 4)
    batter["sixes"] += int(bat_runs == 6)
    card["extras"] += int(not legal)
    card["runs"] += runs
    card["overRuns"] += runs
    card["legalBalls"] += int(legal)
    card["overs"] = overs(card["legalBalls"])
    card["runRate"] = round(6 * card["runs"] / card["legalBalls"], 2) if card["legalBalls"] else 0
    if wicket:
        card["wickets"] += 1
        bowler["wickets"] += 1
        batter["out"] = bowler["name"]
        if card["wickets"] < 10:
            card["ends"][0] = card["wickets"] + 1
    if bat_runs % 2:
        card["ends"].reverse()
    end_over = legal and legal_in_over == 5
    if end_over:
        card["ends"].reverse()
    chasing = state["innings"] == 2
    won = chasing and card["runs"] >= state["target"]
    card["done"] = won or card["wickets"] == 10 or card["legalBalls"] == MAX_OVERS * 6
    if card["done"]:
        if not chasing:
            state["target"] = card["runs"] + 1
        elif won:
            left = 10 - card["wickets"]
            state["result"] = f"Australia win by {left} wicket" + ("s" if left != 1 else "")
        else:
            margin = state["target"] - 1 - card["runs"]
            state["result"] = (f"India win by {margin} run" + ("s" if margin != 1 else "")
                               if margin else "Match tied")
    state["seq"] += 1
    state["lastAt"] = ts
    state["freeHit"] = not card["done"] and (outcome == "Nb" or
                         (state.get("freeHit", False) and not legal))
    card["thisOver"].append(dict(over=over_index+1, label=outcome))
    score = {k: card[k] for k in ("team", "runs", "wickets", "legalBalls", "overs", "runRate", "extras")}
    return dict(type="ball", matchId="demo", seq=state["seq"], gameId=state["gameId"],
                timestamp=ts, innings=state["innings"], over=over_index+1, ball=legal_in_over+1,
                display=f"{over_index}.{legal_in_over+1}", legal=legal, runs=runs, batRuns=bat_runs,
                wicket=wicket, extra=None if legal else outcome, label=outcome,
                batter=batter["name"], bowler=bowler["name"], score=score,
                overRuns=card["overRuns"], overEnd=end_over or card["done"], inningsEnd=card["done"])
