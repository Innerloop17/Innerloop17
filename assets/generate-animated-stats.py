"""Combine contribution statistics and the language chart into an animated SVG."""

import argparse
import json
import math
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

SVG_NAMESPACE = "http://www.w3.org/2000/svg"
ASSET_DIRECTORY = Path(__file__).resolve().parent
STREAK_STATS_URL = "https://streak-stats.demolab.com/?user=Innerloop17&type=json"
FONT_FAMILY = "-apple-system, BlinkMacSystemFont, Segoe UI, Arial, sans-serif"
SAMPLE_STATS = {
    "totalContributions": 877,
    "currentStreak": {"length": 2},
    "longestStreak": {"length": 14},
}

ET.register_namespace("", SVG_NAMESPACE)


def svg_tag(name: str) -> str:
    return f"{{{SVG_NAMESPACE}}}{name}"


def add_svg_element(parent: ET.Element, name: str, **attributes) -> ET.Element:
    # Python argument names use underscores where SVG attributes use hyphens.
    svg_attributes = {
        key.replace("_", "-"): str(value) for key, value in attributes.items()
    }
    return ET.SubElement(parent, svg_tag(name), svg_attributes)


def add_text(
    parent: ET.Element,
    x: int,
    y: int,
    value: str,
    *,
    font_size: int = 14,
    color: str = "#c9d1d9",
    bold: bool = False,
) -> None:
    label = add_svg_element(
        parent,
        "text",
        x=x,
        y=y,
        fill=color,
        font_size=font_size,
        font_family=FONT_FAMILY,
        font_weight="600" if bold else "400",
        text_anchor="middle",
    )
    label.text = value


def add_shine(
    parent: ET.Element,
    center_x: float,
    center_y: float,
    radius: float,
    stroke_width: float,
    *,
    duration: int = 5,
    start_angle: int = 0,
) -> None:
    """Animate a short reflection around a ring without using a blur filter."""
    reflection = add_svg_element(
        parent,
        "g",
        transform=f"rotate({start_angle} {center_x} {center_y})",
        pointer_events="none",
    )
    circumference = 2 * math.pi * radius

    # Shorter, brighter arcs overlap to give the reflection a soft tail.
    layers = [
        (0.23, 0.12, 1),
        (0.14, 0.28, 0.84),
        (0.075, 0.52, 0.65),
        (0.025, 0.92, 0.35),
    ]
    for arc_fraction, opacity, width_scale in layers:
        arc_length = circumference * arc_fraction
        add_svg_element(
            reflection,
            "circle",
            cx=center_x,
            cy=center_y,
            r=radius,
            fill="none",
            stroke="#ecfaff",
            stroke_width=stroke_width * width_scale,
            stroke_opacity=opacity,
            stroke_linecap="round",
            stroke_dasharray=f"{arc_length:.4f} {circumference - arc_length:.4f}",
            stroke_dashoffset=f"{arc_length / 2:.4f}",
        )

    end_angle = start_angle + 360
    add_svg_element(
        reflection,
        "animateTransform",
        attributeName="transform",
        type="rotate",
        values=(
            f"{start_angle} {center_x} {center_y};"
            f"{end_angle} {center_x} {center_y};"
            f"{end_angle} {center_x} {center_y}"
        ),
        keyTimes="0;0.72;1",
        dur=f"{duration}s",
        repeatCount="indefinite",
    )
    add_svg_element(
        reflection,
        "animate",
        attributeName="opacity",
        values="0;1;1;0;0",
        keyTimes="0;0.08;0.65;0.75;1",
        dur=f"{duration}s",
        repeatCount="indefinite",
    )


def read_contribution_counts(stats: dict) -> tuple[int, int, int]:
    try:
        total = int(stats["totalContributions"])
        current_streak = int(stats["currentStreak"]["length"])
        longest_streak = int(stats["longestStreak"]["length"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(
            "The streak response is missing valid contribution counts."
        ) from error

    if min(total, current_streak, longest_streak) < 0:
        raise ValueError("Contribution and streak counts cannot be negative.")

    return total, current_streak, longest_streak


def draw_contribution_stats(parent: ET.Element, stats: dict) -> None:
    total, current_streak, longest_streak = read_contribution_counts(stats)

    for divider_x in (120, 240):
        add_svg_element(
            parent, "path", d=f"M{divider_x} 60 V184", stroke="#484f58", stroke_width=1
        )

    add_svg_element(
        parent,
        "circle",
        cx=180,
        cy=108,
        r=39,
        fill="none",
        stroke="#3479df",
        stroke_width=4.5,
    )
    add_shine(parent, 180, 108, 39, 4.5, start_angle=-90)

    for x, count in ((60, total), (180, current_streak), (300, longest_streak)):
        add_text(
            parent,
            x,
            117,
            f"{count:,}",
            font_size=25,
            color="#e6edf3" if x == 180 else "#58a6ff",
            bold=True,
        )

    add_text(parent, 60, 145, "Total")
    add_text(parent, 60, 162, "Contributions")
    add_text(parent, 180, 169, "Current Streak", bold=True)
    add_text(parent, 300, 153, "Longest Streak")


def load_language_chart(path: Path) -> tuple[ET.Element, float, float]:
    chart = ET.parse(path).getroot()
    dimensions = chart.get("viewBox", "").split()
    if len(dimensions) != 4:
        raise ValueError(f"The language chart needs a viewBox: {path}")

    _, _, width, height = map(float, dimensions)
    if not (
        math.isfinite(width) and math.isfinite(height) and width > 0 and height > 0
    ):
        raise ValueError("The language chart must have positive, finite dimensions.")

    # The donut uses large unfilled circles; legend dots are smaller and filled.
    for circle in chart.iter(svg_tag("circle")):
        radius = float(circle.get("r", "0"))
        if circle.get("fill") == "none" and radius > 20:
            add_shine(
                chart,
                float(circle.get("cx", "0")),
                float(circle.get("cy", "0")),
                radius,
                float(circle.get("stroke-width", "15")),
                start_angle=70,
            )
            break
    else:
        raise ValueError(f"Could not find the donut ring in {path}.")

    return chart, width, height


def combine(language_path: Path, output_path: Path, stats: dict) -> None:
    language_chart, language_width, language_height = load_language_chart(language_path)
    canvas_width = 760
    canvas_height = max(244, language_height)
    language_panel_width = 360
    language_panel_x = 400
    scale = min(language_panel_width / language_width, canvas_height / language_height)

    canvas = ET.Element(
        svg_tag("svg"),
        {
            "width": str(canvas_width),
            "height": str(canvas_height),
            "viewBox": f"0 0 {canvas_width} {canvas_height}",
            "role": "img",
            "aria-label": "GitHub contribution statistics and language distribution",
        },
    )
    title = add_svg_element(canvas, "title")
    title.text = "GitHub statistics and language distribution"

    contribution_panel = add_svg_element(
        canvas, "g", transform=f"translate(0 {(canvas_height - 244) / 2})"
    )
    draw_contribution_stats(contribution_panel, stats)

    # Center both panels vertically and keep the language chart's aspect ratio.
    language_chart.set(
        "x", str(language_panel_x + (language_panel_width - language_width * scale) / 2)
    )
    language_chart.set("y", str((canvas_height - language_height * scale) / 2))
    language_chart.set("width", str(language_width * scale))
    language_chart.set("height", str(language_height * scale))
    canvas.append(language_chart)

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(canvas).write(output_path, encoding="utf-8", xml_declaration=True)


def fetch_stats() -> dict:
    # This public service does not need the GitHub token used by the language script.
    request = Request(
        STREAK_STATS_URL,
        headers={
            "Accept": "application/json",
            "User-Agent": "Innerloop17-profile-statistics",
        },
    )
    try:
        with urlopen(request, timeout=45) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"The streak service returned HTTP {error.code}.") from error
    except (URLError, TimeoutError) as error:
        raise RuntimeError(
            "Could not reach the streak service; try again later."
        ) from error
    except json.JSONDecodeError as error:
        raise RuntimeError("The streak service returned invalid JSON.") from error


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--languages",
        type=Path,
        default=ASSET_DIRECTORY / "languages.svg",
        help="Path to the language distribution SVG.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ASSET_DIRECTORY / "animated-stats.svg",
        help="Where to write the combined statistics SVG.",
    )
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Use example counts without a network request.",
    )
    arguments = parser.parse_args()

    try:
        stats = SAMPLE_STATS if arguments.sample else fetch_stats()
        combine(arguments.languages, arguments.output, stats)
    except (OSError, RuntimeError, ValueError, ET.ParseError) as error:
        parser.exit(
            status=1, message=f"Could not generate animated statistics: {error}\n"
        )

    print(f"Generated {arguments.output}")


if __name__ == "__main__":
    main()
