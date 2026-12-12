import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import faculty


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(faculty.admin.CONTENT.read_bytes())

    def test_remote_role_and_local_bio_merge_but_same_field_conflicts(self):
        with tempfile.TemporaryDirectory() as temp:
            baseline = Path(temp)/"baseline.json"
            baseline.write_text(json.dumps({"base": faculty.snapshot(self.data)}))
            local, remote = copy.deepcopy(self.data), copy.deepcopy(self.data)
            ours = faculty.own_record(local, "zh")
            theirs = faculty.own_record(remote, "zh")
            ours["bio_markdown"] = "本地编辑"
            theirs["role"] = "线上修改"
            with patch.object(faculty, "BASELINE", baseline):
                faculty.reconcile(local, remote, {"profile"})
                self.assertEqual(ours["role"], "线上修改")
                self.assertEqual(ours["bio_markdown"], "本地编辑")
                theirs["bio_markdown"] = "另一份编辑"
                with self.assertRaisesRegex(RuntimeError, "bio_markdown"):
                    faculty.reconcile(local, remote, {"profile"})

    def test_current_paper_selection_edits_in_place_without_losing_credit(self):
        original = faculty.profiles(self.data)
        submitted = {"avatar": original["en"]["avatar"]}
        for lang in ("en", "zh"):
            submitted[lang] = {field: original[lang].get(field,"") for field in faculty.FIELDS}
            works = copy.deepcopy(faculty.papers(self.data, lang))
            works[0]["selected"] = False
            submitted[lang]["publications"] = works
        actual = faculty.merge(self.data, submitted)
        expected = copy.deepcopy(self.data)
        for lang in ("en", "zh"):
            expected[lang]["publications"][0]["selected"] = False
        self.assertEqual(actual, expected)
