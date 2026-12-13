"""Check the responsive assets in both the public and locally previewed site."""
import json
import re
import unittest
from urllib.parse import urljoin, urlsplit

from build import CAMPUS_SKETCHES, ROOT, members, render


class ImageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads((ROOT / "content/site.json").read_text(encoding="utf-8"))

    def test_each_page_uses_existing_responsive_sources(self):
        for lang in ("en", "zh"):
            routes = [("home", None), ("people", None)]
            routes += [(name, None) for name in ("publications", "news", "contact", "recruitment")]
            routes += [("people", group["id"]) for group in self.data["people_categories"]]
            for page, category in routes:
                with self.subTest(lang=lang, page=page, category=category):
                    route = ("/zh/" if lang == "zh" else "/")
                    if page != "home":
                        route += page + "/"
                    if category:
                        route += category + "/"
                    html = render(self.data, lang, page, category)
                    self.assertNotIn("logo-night-hires.png", html)
                    self.assertNotIn("assets/logo.jpg", html)
                    if page == "home":
                        self.assertIn('type="image/avif"', html)
                        self.assertIn('fetchpriority="high"', html)
                        self.assertIn("seu-auditorium-1248.webp", html)
                    elif page != "recruitment" or self.data[lang].get(page, {}).get("enabled"):
                        sketch = CAMPUS_SKETCHES.get(category or page, CAMPUS_SKETCHES["people"])
                        self.assertIn(f"optimized/{sketch}-768.webp", html)
                    for candidates in re.findall(r'srcset="([^"]+)"', html):
                        for candidate in candidates.split(","):
                            src, _ = candidate.split()
                            path = urlsplit(urljoin(route, src)).path
                            self.assertTrue((ROOT / path.lstrip("/")).is_file(), path)

    def test_uploaded_avatar_retains_its_own_url(self):
        person = {"name": "Sample", "category": "masters", "role": "",
                  "avatar": "assets/people/sample.webp"}
        data = {"en": {"people": [person]}}
        custom = members(data, "en", "masters")
        self.assertIn('src="/assets/people/sample.webp"', custom)
        self.assertNotIn("srcset", custom)
        person["avatar"] = "assets/people/default-student.png"
        self.assertIn("optimized/default-student-v2-272.webp", members(data, "en", "masters"))
