"""Profile-scoped edits and publishing are checked without contacting GitHub."""
import base64
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import faculty
from build import validate


class FacultyEditorTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(subprocess.check_output(["git", "show", "HEAD:content/site.json"], cwd=faculty.ROOT))

    def submitted(self, avatar="assets/people/example.png"):
        return {"avatar": avatar,
                "en": {"name": "Example Name", "role": "Faculty", "url": "", "bio_markdown": "## Research\n\n**Secure systems**"},
                "zh": {"name": "示例姓名", "role": "教师", "url": "", "bio_markdown": "## 研究方向\n\n安全系统"}}

    def test_merge_changes_only_named_faculty_records(self):
        source = copy.deepcopy(self.data)
        source["en"]["people"].append({"name": "Another Member", "category": "faculty", "avatar": "assets/people/other.jpg"})
        merged = faculty.merge(source, self.submitted())
        self.assertEqual(next(p for p in merged["en"]["people"] if p["name"] == "Another Member"), source["en"]["people"][-1])
        self.assertEqual(next(p for p in merged["en"]["people"] if p.get("github_username") == "garrisongys")["name"], "Example Name")
        self.assertEqual(next(p for p in merged["zh"]["people"] if p.get("github_username") == "garrisongys")["name"], "示例姓名")
        self.assertEqual(merged["en"]["news"], source["en"]["news"])
        with self.assertRaises(ValueError):
            faculty.merge(source, {**self.submitted(), "news": []})

    def test_orcid_and_publications_stay_with_owner_and_survive_legacy_save(self):
        source = copy.deepcopy(self.data)
        submitted = self.submitted("assets/people/default-male.svg")
        paper = dict(id="doi:10.1234/test", title="Paper", authors="Author", venue="Venue", year=2026,
                     kind="conference", tier="Unrated", selected=True, doi="10.1234/test", url="", pdf_url="", bibtex="")
        for lang in ("en", "zh"):
            submitted[lang].update(orcid="https://orcid.org/0000-0000-0000-0001", publications=[paper])
        updated = faculty.merge(source, submitted)
        validate(updated)
        self.assertEqual(faculty.own_record(updated, "en")["orcid"], "0000-0000-0000-0001")
        self.assertEqual(updated["en"]["publications"], source["en"]["publications"])
        legacy = faculty.merge(updated, self.submitted("assets/people/default-female.svg"))
        self.assertEqual(faculty.own_record(legacy, "en")["publications"][0]["id"], paper["id"])
        self.assertEqual(legacy["en"]["recruitment"], source["en"]["recruitment"])

    def test_authorized_faculty_sync_prefers_current_api_over_cdn(self):
        remote = {"content": base64.b64encode(json.dumps(self.data).encode()).decode()}
        with patch.object(faculty, "STUDENT", False), patch.object(faculty, "gh", return_value=remote) as request, patch.object(faculty, "urlopen") as raw:
            self.assertEqual(faculty.fetch_remote(), self.data)
            self.assertIn("contents/content/site.json", request.call_args.args[0][1])
            raw.assert_not_called()

    def test_fresh_faculty_loads_production_identity_without_orcid_defaults(self):
        production = json.loads(subprocess.check_output(["git", "show", "main:content/site.json"], cwd=faculty.ROOT))
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);content=root/'site.json';content.write_text(json.dumps(production))
            baseline=root/'.local/baseline.json'
            with patch.object(faculty.admin,'CONTENT',content), patch.object(faculty,'OWNER','garrisongys'), patch.object(faculty,'BRANCH','main'), patch.object(faculty,'STUDENT',False), patch.object(faculty,'ROOT',root), patch.object(faculty,'BASELINE',baseline), patch.object(faculty,'fetch_remote',return_value=production), patch.object(faculty,'validate'), patch.object(faculty,'urlopen') as fetch:
                for lang in ('en','zh'):
                    for person in production[lang]['people']:
                        target=root/person['avatar'];target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b'photo')
                faculty.sync_on_start()
                state=faculty.current_state()
                self.assertEqual(state['owner'],'garrisongys');self.assertEqual(state['branch'],'main')
                self.assertEqual(state['profiles']['en']['name'],'Yansong (Garrison) Gao')
                self.assertEqual(state['orcid'],'');self.assertEqual(state['publications'],production['en']['publications'])
                self.assertEqual(state['sync']['state'],'synced')
                edited=json.loads(content.read_text());edited['en']['people'][0]['name']='Local draft';content.write_text(json.dumps(edited))
                faculty.sync_on_start()
                self.assertEqual(json.loads(content.read_text())['en']['people'][0]['name'],'Local draft')
                faculty.sync_on_start(force=True)
                backups=list((root/'.local/backups').glob('*.json'))
                self.assertEqual(len(backups),1)
                self.assertEqual(json.loads(backups[0].read_text())['en']['people'][0]['name'],'Local draft')
                self.assertEqual(json.loads(content.read_text())['en']['people'][0]['name'],'Yansong (Garrison) Gao')

    def test_recruitment_can_be_edited_before_faculty_photo_exists(self):
        source = copy.deepcopy(self.data)
        recruitment = {lang: copy.deepcopy(source[lang]["recruitment"]) for lang in ("en", "zh")}
        recruitment["en"]["body_markdown"] += "\n\nNew details."
        merged = faculty.merge(source, recruitment=recruitment)
        self.assertEqual(merged["en"]["people"], source["en"]["people"])
        self.assertEqual(merged["en"]["news"], source["en"]["news"])
        self.assertIn("New details.", merged["en"]["recruitment"]["body_markdown"])

    def test_incomplete_faculty_can_be_built_as_local_preview(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "assets").mkdir()
            (root / "assets/logo.jpg").write_bytes(b"preview image")
            with patch.object(faculty, "ROOT", root):
                draft = self.submitted(avatar="")
                draft["en"]["name"] = ""
                draft["zh"]["name"] = ""
                prepared = faculty.preview_profile(draft)
                merged = faculty.merge(self.data, prepared)
                self.assertEqual(prepared["avatar"], faculty.DRAFT_AVATAR)
                self.assertEqual(prepared["en"]["name"], faculty.DRAFT_NAMES["en"])
                self.assertTrue((root / faculty.DRAFT_AVATAR).is_file())
                self.assertIn("**Secure systems**", faculty.own_record(merged, "en")["bio_markdown"])
                self.assertEqual(draft["avatar"], "")

    def test_student_editor_only_changes_its_own_profile_and_accepts_default_avatar(self):
        source = copy.deepcopy(self.data)
        submitted = {"category": "phd", "avatar": "assets/people/default-female.svg",
                     "en": {"name": "Student Test", "role": "PhD student", "url": "", "bio_markdown": "", "description": "First line\nSecond line"},
                     "zh": {"name": "测试学生", "role": "博士生", "url": "", "bio_markdown": "", "description": "第一行\n第二行"}}
        with patch.object(faculty, "STUDENT", True), patch.object(faculty, "OWNER", "student-example"):
            merged = faculty.merge(source, submitted)
            validate(merged)
            self.assertEqual(merged["en"]["people"][-1]["github_username"], "student-example")
            self.assertEqual(merged["en"]["people"][-1]["category"], "phd")
            self.assertEqual(merged["en"]["people"][-1]["description"], "First line\nSecond line")
            self.assertEqual(merged["en"]["recruitment"], source["en"]["recruitment"])
            with self.assertRaisesRegex(ValueError, "Recruitment"):
                faculty.merge(source, recruitment={lang: source[lang]["recruitment"] for lang in ("en", "zh")})

    def test_member_binds_once_and_repeated_edits_update_the_same_record(self):
        with tempfile.TemporaryDirectory() as temp:
            binding = Path(temp) / "binding.json"
            content = Path(temp) / "site.json"
            submitted = self.submitted("assets/people/default-male.svg")
            submitted["category"] = "masters"
            with patch.object(faculty, "STUDENT", True), patch.object(faculty, "OWNER", "student-example"), \
                 patch.object(faculty, "BINDING", binding), patch.object(faculty.admin, "CONTENT", content):
                first = faculty.merge(self.data, submitted)
                faculty.bind_member(first)
                content.write_text(json.dumps(first))
                self.assertTrue(faculty.current_state()["category_locked"])
                self.assertEqual(faculty.member_binding()["owner"], "student-example")
                submitted["en"]["name"] = "Renamed Student"
                second = faculty.merge(first, submitted)
                own = [p for p in second["en"]["people"] if p.get("github_username") == "student-example"]
                self.assertEqual(len(own), 1)
                self.assertEqual(own[0]["name"], "Renamed Student")
                submitted["category"] = "phd"
                with self.assertRaisesRegex(ValueError, "已绑定身份"):
                    faculty.merge(second, submitted)
                with patch.object(faculty, "OWNER", ""), patch.object(faculty, "sync_on_start") as sync:
                    with self.assertRaisesRegex(RuntimeError, "已绑定 student-example"):
                        faculty.select_student_owner("another-student")
                    sync.assert_not_called()

    def test_first_registration_only_allows_phd_or_masters(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(faculty, "STUDENT", True), patch.object(faculty, "OWNER", "new-student"), \
                 patch.object(faculty, "BINDING", Path(temp) / "absent.json"):
                submitted = {**self.submitted("assets/people/default-male.svg"), "category": "faculty"}
                with self.assertRaisesRegex(ValueError, "博士生或硕士生"):
                    faculty.merge(self.data, submitted)

    def test_packaged_editor_requires_its_own_remote_baseline(self):
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(faculty, "BASELINE", Path(temp) / "absent.json"), \
                 patch.object(faculty.sys, "frozen", True, create=True), \
                 patch.object(faculty.subprocess, "check_output") as git:
                with self.assertRaisesRegex(RuntimeError, "同步基线"):
                    faculty.baseline_hash("profile")
                git.assert_not_called()

    def test_member_sync_uses_authenticated_api(self):
        response = {"content": base64.b64encode(json.dumps(self.data).encode()).decode()}
        with patch.object(faculty, "STUDENT", True), patch.object(faculty, "gh", return_value=response) as gh, \
             patch.object(faculty, "urlopen") as anonymous:
            self.assertEqual(faculty.fetch_remote(), self.data)
            gh.assert_called_once()
            anonymous.assert_not_called()

    def test_student_publish_with_default_avatar_only_updates_own_record(self):
        source = copy.deepcopy(self.data)
        submitted = {"category": "masters", "avatar": "assets/people/default-male.svg",
                     "en": {"name": "Student Test", "role": "Master's student", "url": "", "bio_markdown": "", "description": "Line one"},
                     "zh": {"name": "测试学生", "role": "硕士生", "url": "", "bio_markdown": "", "description": "第一行"}}
        with patch.object(faculty, "STUDENT", True), patch.object(faculty, "OWNER", "student-example"):
            local = faculty.merge(source, submitted)
            with tempfile.TemporaryDirectory() as temp:
                content = Path(temp) / "site.json"
                content.write_text(json.dumps(local))
                remote_file = {"sha": "old", "content": base64.b64encode(json.dumps(source).encode()).decode()}
                with patch.object(faculty.admin, "CONTENT", content), \
                     patch.object(faculty, "baseline_hash", side_effect=lambda scope: faculty.profile_hash(source) if scope == "profile" else faculty.recruitment_hash(source)), \
                     patch.object(faculty, "connection", return_value={"connected": True}), \
                     patch.object(faculty, "save_baseline"), patch.object(faculty, "gh") as gh:
                    gh.side_effect = [remote_file, {"commit": {"sha": "student-sha"}}]
                    result = faculty.publish_profile()
                    uploaded = json.loads(base64.b64decode(gh.call_args_list[-1].args[1]["content"]))
            self.assertEqual(result["commit"], "student-sha")
            self.assertEqual(gh.call_count, 2)
            self.assertEqual(uploaded["en"]["people"][-1]["category"], "masters")
            self.assertEqual(uploaded["en"]["recruitment"], source["en"]["recruitment"])

    def test_publish_merges_latest_remote_content_and_uploads_photo_first(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root / "assets/people/example.png"
            image.parent.mkdir(parents=True)
            image.write_bytes(b"sample photo bytes")
            local = faculty.merge(self.data, self.submitted())
            content = root / "site.json"
            content.write_text(json.dumps(local))
            remote = copy.deepcopy(self.data)
            remote["en"]["news"].append({"title": "Remote news", "date": "2026-11-05"})
            file = {"sha": "old", "content": base64.b64encode(json.dumps(remote).encode()).decode()}
            with patch.object(faculty, "ROOT", root), patch.object(faculty.admin, "CONTENT", content), \
                 patch.object(faculty, "BASELINE", root / "baseline.json"), \
                 patch.object(faculty, "baseline_hash", side_effect=lambda scope: faculty.profile_hash(remote) if scope == "profile" else faculty.recruitment_hash(remote)), \
                 patch.object(faculty, "connection", return_value={"connected": True}), \
                 patch.object(faculty.subprocess, "check_output", return_value="head"), \
                 patch.object(faculty, "gh") as gh:
                gh.side_effect = [file, FileNotFoundError(), {"commit": {"sha": "image"}}, {"commit": {"sha": "content"}}]
                result = faculty.publish_profile()
                uploaded = json.loads(base64.b64decode(gh.call_args_list[-1].args[1]["content"]))
        self.assertEqual(result["commit"], "content")
        self.assertEqual(uploaded["en"]["news"][-1]["title"], "Remote news")
        self.assertEqual(uploaded["en"]["people"][0]["github_username"], "garrisongys")
        self.assertEqual(uploaded["zh"]["people"][0]["avatar"], "assets/people/example.png")

    def test_recruitment_only_publish_needs_no_photo_and_targets_test_branch(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            local = copy.deepcopy(self.data)
            local["en"]["recruitment"]["body_markdown"] += "\n\nTest update."
            content = root / "site.json"
            content.write_text(json.dumps(local))
            remote = copy.deepcopy(self.data)
            remote["en"]["news"].append({"title": "Other news", "date": "2026-11-05"})
            file = {"sha": "old", "content": base64.b64encode(json.dumps(remote).encode()).decode()}
            baseline = lambda scope: faculty.profile_hash(self.data) if scope == "profile" else faculty.recruitment_hash(self.data)
            with patch.object(faculty, "BRANCH", "faculty-editor-test"), patch.object(faculty.admin, "CONTENT", content), \
                 patch.object(faculty, "BASELINE", root / "baseline.json"), \
                 patch.object(faculty, "baseline_hash", side_effect=baseline), \
                 patch.object(faculty, "connection", return_value={"connected": True}), \
                 patch.object(faculty, "gh") as gh:
                gh.side_effect = [file, {"commit": {"sha": "test-content"}}]
                result = faculty.publish_profile()
                uploaded = json.loads(base64.b64decode(gh.call_args_list[-1].args[1]["content"]))
        self.assertEqual(result["branch"], "faculty-editor-test")
        self.assertEqual(gh.call_count, 2)
        self.assertEqual(gh.call_args_list[-1].args[1]["branch"], "faculty-editor-test")
        self.assertEqual(uploaded["en"]["news"][-1]["title"], "Other news")
        self.assertIn("Test update.", uploaded["en"]["recruitment"]["body_markdown"])
