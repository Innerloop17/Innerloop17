"""Generate the profile's language chart from GitHub repository statistics."""

import argparse
from collections import Counter
import json
import math
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

ASSET_DIRECTORY = Path(__file__).resolve().parent
PROFILE_REPOSITORY = "innerloop17"
LANGUAGE_COLORS = {
    "Python": "#3572A5",
    "JavaScript": "#f1e05a",
    "HTML": "#e34c26",
    "CSS": "#563d7c",
    "Dart": "#00B4AB",
    "C++": "#f34b7d",
    "C": "#555555",
    "Cuda": "#76B900",
    "CUDA": "#76B900",
    "MATLAB": "#e16737",
    "TypeScript": "#3178c6",
    "Shell": "#89e051",
    "PowerShell": "#012456",
    "Other": "#8b949e",
}


def fetch_github_json(api_path: str, token: str):
    request = Request(
        "https://api.github.com" + api_path,
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(
            f"GitHub API returned HTTP {error.code} for {api_path}."
        ) from error
    except (URLError, TimeoutError) as error:
        raise RuntimeError(f"Could not reach the GitHub API for {api_path}.") from error
    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"GitHub API returned invalid JSON for {api_path}."
        ) from error


def collect_languages(token: str) -> Counter[str]:
    """Count language bytes across owned repositories, excluding forks and this profile."""
    languages = Counter()
    page = 1

    while True:
        repositories = fetch_github_json(
            f"/user/repos?affiliation=owner&per_page=100&page={page}", token
        )
        if not repositories:
            break

        for repository in repositories:
            if repository["fork"] or repository["name"].lower() == PROFILE_REPOSITORY:
                continue

            repository_languages = fetch_github_json(
                f"/repos/{repository['full_name']}/languages", token
            )
            # Notebook bytes count as Python in this profile's language chart.
            if "Jupyter Notebook" in repository_languages:
                notebook_bytes = repository_languages.pop("Jupyter Notebook")
                repository_languages["Python"] = (
                    repository_languages.get("Python", 0) + notebook_bytes
                )

            languages.update(repository_languages)

        page += 1

    return languages


def render_language_chart(languages: Counter[str]) -> str:
    total_bytes = sum(languages.values())
    if total_bytes <= 0:
        raise ValueError("No eligible language data found.")

    displayed_languages = languages.most_common(7)
    remaining_bytes = total_bytes - sum(count for _, count in displayed_languages)
    if remaining_bytes > 0:
        displayed_languages.append(("Other", remaining_bytes))

    width, height = 360, 244
    center_x, center_y = 78, 128
    radius = 48
    stroke_width = 15
    legend_x = 154
    legend_spacing = 22
    legend_y = center_y - (len(displayed_languages) - 1) * legend_spacing / 2
    circumference = 2 * math.pi * radius

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
        f'height="{height}" viewBox="0 0 {width} {height}">',
        '<rect width="100%" height="100%" rx="10" fill="none"/>',
        f'<text x="{width / 2}" y="25" fill="#58a6ff" font-size="16" '
        'font-family="Arial" font-weight="bold" text-anchor="middle">'
        "Language Distribution</text>",
        f'<circle cx="{center_x}" cy="{center_y}" r="{radius}" fill="none" '
        f'stroke="#21262d" stroke-width="{stroke_width}"/>',
    ]

    cumulative_length = 0
    for language, byte_count in displayed_languages:
        segment_length = byte_count / total_bytes * circumference
        color = LANGUAGE_COLORS.get(language, LANGUAGE_COLORS["Other"])
        svg.append(
            f'<circle cx="{center_x}" cy="{center_y}" r="{radius}" fill="none" '
            f'stroke="{color}" stroke-width="{stroke_width}" '
            f'stroke-dasharray="{segment_length} {circumference - segment_length}" '
            f'stroke-dashoffset="{-cumulative_length}" '
            f'transform="rotate(-90 {center_x} {center_y})"/>'
        )
        cumulative_length += segment_length

    svg.extend(
        [
            f'<text x="{center_x}" y="{center_y - 4}" text-anchor="middle" '
            'fill="#c9d1d9" font-size="13" font-family="Arial">Top</text>',
            f'<text x="{center_x}" y="{center_y + 11}" text-anchor="middle" '
            'fill="#c9d1d9" font-size="13" font-family="Arial">Languages</text>',
        ]
    )

    for index, (language, byte_count) in enumerate(displayed_languages):
        row_y = legend_y + index * legend_spacing
        percentage = 100 * byte_count / total_bytes
        color = LANGUAGE_COLORS.get(language, LANGUAGE_COLORS["Other"])
        svg.extend(
            [
                f'<circle cx="{legend_x}" cy="{row_y}" r="4" fill="{color}"/>',
                f'<text x="{legend_x + 12}" y="{row_y + 4}" fill="#c9d1d9" '
                f'font-size="14" font-family="Arial">{escape(language)}</text>',
                f'<text x="334" y="{row_y + 4}" text-anchor="end" fill="#c9d1d9" '
                f'font-size="14" font-family="Arial">{percentage:.1f}%</text>',
            ]
        )

    svg.append("</svg>")
    return "\n".join(svg)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ASSET_DIRECTORY / "languages.svg",
        help="Where to write the language distribution SVG.",
    )
    arguments = parser.parse_args()

    token = os.environ.get("GH_TOKEN")
    if not token:
        parser.error("Set GH_TOKEN to a GitHub token with access to your repositories.")

    try:
        languages = collect_languages(token)
        svg = render_language_chart(languages)
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(svg, encoding="utf-8")
    except (OSError, RuntimeError, ValueError) as error:
        parser.exit(
            status=1, message=f"Could not generate language statistics: {error}\n"
        )

    print(f"Generated {arguments.output}")


if __name__ == "__main__":
    main()
