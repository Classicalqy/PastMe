"""Private rating progress, anonymization and scorer compatibility."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pastme import blind
from pastme.ablation import scores


class BallotTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.q = [dict(id=k+"01", date="2024-06-10", clock="12:00", question="问题"+k) for k in "FTDS"]
        self.rubric = {r["id"]:dict(answer="B", guide="private guide", points=["要点一","要点二"],
                                    before=[dict(at="2024-06-10 09:00:00", row=33, quote="before only")],
                                    after=[dict(quote="held-out text")]) for r in self.q}
        self.sheet = [dict(r, answers=["回复一","回复二","回复三"], ratings=[None]*3) for r in self.q]
        blind.save(self.folder/"blind.json", self.sheet)
        self.b = self.open()
        self.votes = [[dict(selected=[],unsupported=False),dict(selected=[0],unsupported=True),
                       dict(selected=[1,0],unsupported=False)], [False, True, False], ["B","A","-"], [1,2,1]]

    def open(self):
        return blind.Ballot(self.folder, self.q, self.rubric)

    def test_no_key_reference_answer_or_later_evidence(self):
        state = self.b.view()
        text = json.dumps(state)
        for marker in ('"id"', '"answer"', '"row"', "guide", "held-out", "Baseline", "RAG", "Past Me"):
            self.assertNotIn(marker,text)
        self.assertEqual(text.count("before only"), 2)
        self.assertNotIn("points",state["items"][2])
        self.assertFalse((self.folder/"ballot.json").exists())

    def test_draft_resume_score_and_lock(self):
        draft = dict(revision=0, position=2, votes=deepcopy(self.votes), finish=False)
        draft["votes"][0][0]["unsupported"] = None
        self.b.update(draft)
        self.b = self.open()
        self.assertEqual(self.b.view()["position"],2)
        self.assertEqual(self.b.view()["votes"],draft["votes"])
        self.assertFalse(self.b.final.exists())
        with self.assertRaises(blind.Conflict):
            self.b.update(draft)
        with self.assertRaises(ValueError):
            self.b.update(dict(draft, revision=1, finish=True))
        self.b.update(dict(draft,revision=1,finish=True,votes=self.votes))
        self.b = self.open()
        self.assertTrue(self.b.view()["finished"])
        with self.assertRaises(blind.Conflict):
            self.b.update(dict(draft, revision=2))
        rated = blind.load(self.b.final)
        self.assertEqual(rated[0]["ratings"][0], dict(hits=0, unsupported=False))
        self.assertEqual(rated[0]["ratings"][2], dict(hits=2, unsupported=False))
        report = scores(rated, {q["id"]:["Baseline","RAG","Past Me"] for q in self.q},self.rubric)
        self.assertEqual(report["voice"]["Past Me vs Baseline"]["ties"],1)
        self.assertEqual(blind.load(self.folder/"blind.json"),self.sheet)

    def test_invalid_vote_types_or_duplicates_never_written(self):
        for i,v in [(0, dict(selected=[0,0], unsupported=True)), (0,dict(selected=[3],unsupported=False)),
                    (0,dict(selected=[],unsupported=0)), (1,0), (2,"C"), (3,True), (3,4)]:
            data = deepcopy(self.votes)
            data[i][0] = v
            with self.assertRaises(ValueError):
                self.b.update(dict(revision=0,position=0,finish=True,votes=data))
        self.assertFalse(self.b.draft.exists())
        self.assertFalse(self.b.final.exists())
