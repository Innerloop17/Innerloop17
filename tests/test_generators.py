"""Run with: python -m unittest discover -s tests -v"""

from collections import Counter
from copy import deepcopy
import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import xml.etree.ElementTree as ET

REPOSITORY = Path(__file__).resolve().parents[1]
ASSETS = REPOSITORY / "assets"
SVG = "{http://www.w3.org/2000/svg}"


def load_script(filename):
    specification = importlib.util.spec_from_file_location(filename, ASSETS / filename)
    module = importlib.util.module_from_spec(specification)
    specification.loader.exec_module(module)
    return module


language_stats = load_script("generate-language-stats.py")
animated_stats = load_script("generate-animated-stats.py")
light_theme = load_script("make-light-theme.py")


class LanguageStatisticsTests(unittest.TestCase):
    def test_collection_pages_through_repositories_and_merges_notebooks(self):
        responses = {
            "/user/repos?affiliation=owner&per_page=100&page=1": [
                {"name": "research", "full_name": "user/research", "fork": False},
                {"name": "fork", "full_name": "user/fork", "fork": True},
                {"name": "Innerloop17", "full_name": "user/Innerloop17", "fork": False},
            ],
            "/user/repos?affiliation=owner&per_page=100&page=2": [
                {"name": "tools", "full_name": "user/tools", "fork": False},
            ],
            "/user/repos?affiliation=owner&per_page=100&page=3": [],
            "/repos/user/research/languages": {"Python": 100, "Jupyter Notebook": 50},
            "/repos/user/tools/languages": {"C++": 60, "Python": 25},
        }
        with patch.object(
            language_stats,
            "fetch_github_json",
            side_effect=lambda path, token: deepcopy(responses[path]),
        ) as fetch:
            counts = language_stats.collect_languages("test-token")

        self.assertEqual(counts, Counter({"Python": 175, "C++": 60}))
        self.assertEqual(fetch.call_count, 5)

    def test_github_requests_have_a_timeout(self):
        with patch.object(
            language_stats, "urlopen", return_value=io.BytesIO(b"[]")
        ) as open_url:
            self.assertEqual(
                language_stats.fetch_github_json("/user/repos", "test-token"), []
            )
        self.assertEqual(open_url.call_args.kwargs["timeout"], 30)

    def test_github_errors_keep_the_status_without_exposing_the_token(self):
        error = HTTPError(
            "https://api.github.com/user/repos", 403, "Forbidden", {}, None
        )
        with patch.object(language_stats, "urlopen", side_effect=error):
            with self.assertRaises(RuntimeError) as raised:
                language_stats.fetch_github_json("/user/repos", "test-token")
        self.assertIn("HTTP 403", str(raised.exception))
        self.assertNotIn("test-token", str(raised.exception))

    def test_empty_language_data_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "No eligible language data"):
            language_stats.render_language_chart(Counter())

    def test_chart_groups_small_languages_and_escapes_labels(self):
        counts = Counter(
            {
                "Python": 40,
                "Tools & scripts": 20,
                "C++": 10,
                "Rust": 9,
                "JavaScript": 8,
                "Ruby": 7,
                "Go": 5,
                "Java": 1,
            }
        )
        chart = ET.fromstring(language_stats.render_language_chart(counts))
        labels = [element.text for element in chart.iter(SVG + "text")]
        self.assertIn("Tools & scripts", labels)
        self.assertIn("Other", labels)
        self.assertIn("1.0%", labels)
        self.assertNotIn("Java", labels)


class AnimatedStatisticsTests(unittest.TestCase):
    def test_invalid_counts_leave_the_previous_output_untouched(self):
        invalid_responses = [
            {},
            {
                "totalContributions": 1,
                "currentStreak": None,
                "longestStreak": {"length": 1},
            },
            {
                "totalContributions": -1,
                "currentStreak": {"length": 1},
                "longestStreak": {"length": 1},
            },
        ]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "stats.svg"
            output.write_text("previous output", encoding="utf-8")
            for response in invalid_responses:
                with self.subTest(response=response):
                    with self.assertRaises(ValueError):
                        animated_stats.combine(
                            ASSETS / "languages.svg", output, response
                        )
                    self.assertEqual(
                        output.read_text(encoding="utf-8"), "previous output"
                    )

    def test_zero_width_chart_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "languages.svg"
            source.write_text(
                f'<svg xmlns="{animated_stats.SVG_NAMESPACE}" viewBox="0 0 0 244"/>',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "positive, finite dimensions"):
                animated_stats.load_language_chart(source)

    def test_streak_service_failures_are_reported_clearly(self):
        with patch.object(animated_stats, "urlopen", side_effect=URLError("offline")):
            with self.assertRaisesRegex(
                RuntimeError, "Could not reach the streak service"
            ):
                animated_stats.fetch_stats()
        with patch.object(
            animated_stats, "urlopen", return_value=io.BytesIO(b"not JSON")
        ):
            with self.assertRaisesRegex(RuntimeError, "invalid JSON"):
                animated_stats.fetch_stats()

    def test_sample_commands_work_outside_the_repository(self):
        with tempfile.TemporaryDirectory() as directory:
            dark_output = Path(directory) / "stats.svg"
            light_output = Path(directory) / "stats-light.svg"
            commands = [
                [
                    sys.executable,
                    "-B",
                    str(ASSETS / "generate-animated-stats.py"),
                    "--sample",
                    "--output",
                    str(dark_output),
                ],
                [
                    sys.executable,
                    "-B",
                    str(ASSETS / "make-light-theme.py"),
                    "--source",
                    str(dark_output),
                    "--output",
                    str(light_output),
                ],
            ]
            for command in commands:
                completed = subprocess.run(
                    command, cwd=directory, capture_output=True, text=True, timeout=15
                )
                self.assertEqual(completed.returncode, 0, completed.stderr)

            dark = ET.parse(dark_output).getroot()
            bright = ET.parse(light_output).getroot()
            labels = [element.text for element in dark.iter(SVG + "text")]
            self.assertTrue({"877", "2", "14", "Current Streak"}.issubset(labels))
            self.assertEqual(dark.get("viewBox"), bright.get("viewBox"))
            self.assertEqual(len(list(dark.iter(SVG + "animateTransform"))), 2)
            self.assertEqual(len(list(bright.iter(SVG + "animateTransform"))), 2)


class LightThemeTests(unittest.TestCase):
    def test_conversion_preserves_language_colors_geometry_and_animation(self):
        source = f"""<svg xmlns="{light_theme.SVG_NAMESPACE}">
          <text fill="#C9D1D9" x="10" y="20">#c9d1d9</text>
          <circle r="48" fill="none" stroke="#3572A5"/>
          <circle r="48" fill="none" stroke="#21262d"/>
          <rect fill="#0d1117" width="360" height="244"/>
          <animate attributeName="opacity" values="0;1;0" dur="5s"/>
        </svg>"""
        dark = ET.fromstring(source)
        bright = deepcopy(dark)
        light_theme.convert_to_light_theme(bright)

        self.assertEqual(bright.find(SVG + "text").get("fill"), "#24292f")
        self.assertEqual(bright.find(SVG + "text").text, "#c9d1d9")
        circles = bright.findall(SVG + "circle")
        self.assertEqual(circles[0].get("stroke"), "#3572A5")
        self.assertEqual(circles[1].get("stroke"), "#d0d7de")
        self.assertEqual(bright.find(SVG + "rect").get("fill"), "none")
        for original, converted in zip(dark.iter(), bright.iter()):
            original_geometry = {
                key: value
                for key, value in original.attrib.items()
                if key not in ("fill", "stroke")
            }
            converted_geometry = {
                key: value
                for key, value in converted.attrib.items()
                if key not in ("fill", "stroke")
            }
            self.assertEqual(original_geometry, converted_geometry)


if __name__ == "__main__":
    unittest.main()
