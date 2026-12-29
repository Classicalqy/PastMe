"""Offline contract tests. No personal archive, network or evaluation runs."""
import json
from random import Random
from unittest import TestCase

from pastme import ablation as ab


class AblationTests(TestCase):
    def test_blinding_macro_averages_and_tie_credit(self):
        ids = ["F01","F02","T01","D01","S01","S02"]
        questions = [dict(id=k,question="同一题") for k in ids]
        answers = {(k,arm):{"text":str(n),"tokens":7} for k in ids for n,arm in enumerate(ab.ARMS)}
        sheet, mapping = ab.blind(questions,answers,Random(8))
        self.assertNotIn("tokens",json.dumps(sheet))
        self.assertNotIn("Past Me",json.dumps(sheet))
        rubric = {k:{} for k in ids}
        rubric["F01"]["points"] = ["a","b"]
        rubric["F02"]["points"] = ["c","d","e"]
        rubric["D01"]["answer"] = "B"
        with self.assertRaises(ValueError):
            ab.scores(sheet,mapping,rubric)
        for item in sheet:
            votes = {"F01":[{"hits":1,"unsupported":False}]*3, "F02":[{"hits":0,"unsupported":True}]*3,
                     "T01":[False,True,False], "D01":["-","A","B"], "S01":[3,2,1], "S02":[2,1,1]}
            item["ratings"] = [votes[item["id"]][int(t)] for t in item["answers"]]
        report = ab.scores(sheet,mapping,rubric)
        full = report["arms"]["Past Me"]
        self.assertEqual(full["fact_recall"],dict(rate=.25,n=2))
        self.assertEqual(full["unsupported"]["rate"],.5)
        self.assertEqual(full["decision"]["rate"],1)
        self.assertEqual(full["time_leak"]["rate"],0)
        self.assertEqual(report["voice"]["Past Me vs RAG"],dict(wins=1,ties=1,losses=0,rate=.75))
