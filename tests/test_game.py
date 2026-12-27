import unittest
import tempfile
from pathlib import Path

from krikbuzz.game import advance, new_game, next_pick, points
from krikbuzz.store import Store, Problem


class ScoringTests(unittest.TestCase):
    def test_illegal_ball_strike_and_run_rate(self):
        match = new_game()
        a = advance(match,1,"Wd")
        self.assertEqual((a["legal"],a["score"]["overs"],a["runs"]),(False,"0.0",1))
        self.assertEqual(next_pick(match)["over"],2)
        b = advance(match,2,"Nb")
        self.assertEqual(b["score"]["legalBalls"],0)
        self.assertTrue(match["freeHit"])
        c = advance(match,3,"1")
        self.assertFalse(match["freeHit"])
        self.assertEqual((c["score"]["runRate"],c["score"]["extras"]),(18.0,2))
        d = advance(match,4,"W")
        self.assertNotEqual(c["batter"],d["batter"])
        self.assertEqual(d["score"]["wickets"],1)
        for x in "0246":
            ball = advance(match,5,x)
        self.assertTrue(ball["overEnd"])
        self.assertEqual((ball["overRuns"],ball["score"]["overs"]),(15,"1.0"))
        self.assertEqual(next_pick(match)["over"],2)
        self.assertEqual(advance(match,6,"1")["batter"],c["batter"])

    def test_prediction_matrix(self):
        for runs,row in [(0,[10,3,0]),(5,[10,3,0]),(6,[3,10,3]),(10,[3,10,3]),(11,[0,3,10])]:
            self.assertEqual([points(b,runs) for b in ("0-5","6-10","11+")],row)

    def test_chase_rollover_and_seq(self):
        state = new_game()
        for i in range(10):
            advance(state,i,"W")
        self.assertEqual(state["target"],1)
        self.assertEqual(next_pick(state),dict(gameId=1,innings=2,over=1))
        chase = advance(state,11,"Wd")
        self.assertTrue(chase["inningsEnd"])
        self.assertEqual(state["result"],"Australia win by 10 wickets")
        self.assertEqual(next_pick(state),dict(gameId=2,innings=1,over=1))
        first = advance(state,12,"6")
        self.assertEqual((first["gameId"],first["seq"],first["innings"]),(2,12,1))
        self.assertEqual(first["score"]["runs"],6)

    def test_two_complete_innings_tie(self):
        state = new_game()
        for i in range(240):
            ball = advance(state,i,"0")
            self.assertEqual(ball["seq"],i+1)
        self.assertEqual(state["result"],"Match tied")
        for c in state["cards"]:
            self.assertEqual(c["overs"],"20.0")
            self.assertEqual([b["balls"] for b in c["bowlers"]],[24]*5)

    def test_two_writers_persistence_and_void(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"match.db"
            a,b = Store(path,interval=30000),Store(path,interval=30000)
            self.addCleanup(a.db.close)
            self.addCleanup(b.db.close)
            a.db.execute("INSERT INTO users VALUES (1,'a@b.test','One','unused','fan')")
            self.assertIsNotNone(a.tick(outcome="Wd"))
            self.assertIsNone(b.tick())
            with self.assertRaises(Problem):
                b.predict(1,dict(innings=1,over=1,bucket="0-5"))
            for _ in range(7):
                a.tick(True,"W")
            pick = dict(innings=1,over=3,bucket="0-5")
            b.predict(1,pick)
            with self.assertRaises(Problem):
                a.predict(1,pick)
            for _ in range(3):
                b.tick(True,"W")
            self.assertEqual(a.picks(1)[0]["void"],1)
            self.assertEqual(a.state()["seq"],11)
            c = Store(path)
            self.assertEqual(c.balls(10,11)[0]["score"]["wickets"],10)
            c.db.close()
            a.db.close()
            b.db.close()
