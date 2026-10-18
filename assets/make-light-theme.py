"""Create the light-theme version of the profile statistics SVG."""

import argparse
from pathlib import Path
import xml.etree.ElementTree as ET

ASSET_DIRECTORY = Path(__file__).resolve().parent
SVG_NAMESPACE = "http://www.w3.org/2000/svg"
TEXT_COLORS = {
    "#58a6ff": "#0969da",
    "#79c0ff": "#0969da",
    "#c9d1d9": "#24292f",
    "#e6edf3": "#24292f",
    "#f0f6fc": "#24292f",
    "#8b949e": "#57606a",
    "#ffffff": "#24292f",
    "#f8fafc": "#24292f",
}
BORDER_COLORS = {
    "#21262d": "#d0d7de",
    "#30363d": "#d0d7de",
    "#484f58": "#d0d7de",
    "#3479df": "#0969da",
}
SHAPE_TAGS = {"circle", "path", "line", "rect"}

ET.register_namespace("", SVG_NAMESPACE)


def convert_to_light_theme(svg: ET.Element) -> None:
    """Adjust text and borders while preserving language colors and animations."""
    for element in svg.iter():
        tag_name = element.tag.rsplit("}", 1)[-1]
        if tag_name not in SHAPE_TAGS and tag_name != "text":
            continue

        fill = element.get("fill", "").lower()
        if tag_name == "text":
            if fill in TEXT_COLORS:
                element.set("fill", TEXT_COLORS[fill])
        elif fill == "#0d1117":
            element.set("fill", "none")

        stroke = element.get("stroke", "").lower()
        if tag_name in SHAPE_TAGS and stroke in BORDER_COLORS:
            element.set("stroke", BORDER_COLORS[stroke])


def write_light_theme(source_path: Path, output_path: Path) -> None:
    document = ET.parse(source_path)
    convert_to_light_theme(document.getroot())
    output_path.parent.mkdir(parents=True, exist_ok=True)
    document.write(output_path, encoding="utf-8", xml_declaration=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=ASSET_DIRECTORY / "animated-stats.svg",
        help="The dark-theme statistics SVG to convert.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ASSET_DIRECTORY / "animated-stats-light.svg",
        help="Where to write the light-theme SVG.",
    )
    arguments = parser.parse_args()

    try:
        write_light_theme(arguments.source, arguments.output)
    except (OSError, ET.ParseError) as error:
        parser.exit(status=1, message=f"Could not generate the light theme: {error}\n")

    print(f"Generated {arguments.output}")


if __name__ == "__main__":
    main()
