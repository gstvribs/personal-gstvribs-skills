#!/usr/bin/env python3
"""Automate mermaid diagram embedding in Confluence.

Accepts mermaid code (file or stdin), renders to PNG, and outputs
Confluence storage format image macro snippet.

Usage:
    # From file
    python3 mermaid_embedder.py --input diagram.mmd --page-id 123456

    # From stdin
    echo 'flowchart LR; A --> B' | python3 mermaid_embedder.py --page-id 123456

    # Output to file
    python3 mermaid_embedder.py --input diagram.mmd --page-id 123456 --output /tmp/snippet.html
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile


def read_mermaid_input(input_path=None):
    """Read mermaid code from file or stdin.

    Args:
        input_path: Path to .mmd file, or None to read from stdin.

    Returns:
        Mermaid code as a string.

    Raises:
        FileNotFoundError: If input_path does not exist.
        ValueError: If input is empty.
    """
    if input_path:
        if not os.path.isfile(input_path):
            raise FileNotFoundError(f"Input file not found: {input_path}")
        with open(input_path, "r") as f:
            code = f.read()
    else:
        code = sys.stdin.read()

    code = code.strip()
    if not code:
        raise ValueError("Mermaid input is empty")
    return code


def render_mermaid_to_png(mermaid_code, output_path, width=800):
    """Render mermaid code to PNG image.

    Tries mmdr first (pure Rust, fast): mmdr SVG -> cairosvg PNG, then mmdr
    direct PNG. Falls back to mermaid-cli (mmdc) if mmdr is missing or fails.

    Args:
        mermaid_code: Mermaid diagram code string.
        output_path: Path to write the PNG file.
        width: Desired width in pixels (default 800).

    Returns:
        Path to the rendered PNG file.

    Raises:
        RuntimeError: If rendering fails with all available methods.
    """
    # Write mermaid code to temp file
    tmpdir = tempfile.mkdtemp(prefix="mermaid_")
    mmd_path = os.path.join(tmpdir, "diagram.mmd")
    svg_path = os.path.join(tmpdir, "diagram.svg")

    try:
        with open(mmd_path, "w") as f:
            f.write(mermaid_code)

        # Try mmdr first
        mmdr_path = shutil.which("mmdr")
        if mmdr_path:
            # Render SVG with mmdr (text is reliable in SVG)
            result = subprocess.run(
                [mmdr_path, mmd_path, "-o", svg_path],
                capture_output=True, text=True, timeout=30,
            )
            if result.returncode == 0 and os.path.isfile(svg_path):
                # Convert SVG to PNG with cairosvg if available
                if _convert_svg_to_png(svg_path, output_path, width):
                    return output_path

                # Try mmdr direct PNG as fallback
                result = subprocess.run(
                    [mmdr_path, mmd_path, "-o", output_path],
                    capture_output=True, text=True, timeout=30,
                )
                if result.returncode == 0 and os.path.isfile(output_path):
                    return output_path

        # Fall back to mermaid-cli (npm install -g @mermaid-js/mermaid-cli)
        mmdc_path = shutil.which("mmdc")
        if mmdc_path:
            result = subprocess.run(
                [mmdc_path, "-i", mmd_path, "-o", output_path, "-w", str(width)],
                capture_output=True, text=True, timeout=120,
            )
            if result.returncode == 0 and os.path.isfile(output_path):
                return output_path

        raise RuntimeError(
            "Could not render mermaid diagram. Install mmdr (+ cairosvg) or "
            "mermaid-cli (mmdc). "
            f"Tried mmdr at: {mmdr_path or 'not found'}, mmdc at: {mmdc_path or 'not found'}"
        )
    finally:
        # Cleanup temp files (but not output_path)
        try:
            os.unlink(mmd_path)
        except OSError:
            pass
        try:
            os.unlink(svg_path)
        except OSError:
            pass
        try:
            os.rmdir(tmpdir)
        except OSError:
            pass


def _convert_svg_to_png(svg_path, png_path, width=800):
    """Convert SVG to PNG using cairosvg.

    Args:
        svg_path: Path to input SVG file.
        png_path: Path to output PNG file.
        width: Desired output width in pixels.

    Returns:
        True if conversion succeeded, False otherwise.
    """
    try:
        import cairosvg
        cairosvg.svg2png(
            url=svg_path,
            write_to=png_path,
            output_width=width,
        )
        return os.path.isfile(png_path)
    except ImportError:
        return False
    except Exception:
        return False


def format_confluence_image_macro(filename, width=None):
    """Generate Confluence storage format image macro snippet.

    Args:
        filename: Attachment filename (the name as uploaded to Confluence).
        width: Optional width in pixels for the displayed image.

    Returns:
        String with the Confluence storage format XHTML snippet.
    """
    width_param = ""
    if width:
        width_param = f'<ac:parameter ac:name="width">{width}</ac:parameter>'

    return (
        f'<ac:image>{width_param}'
        f'<ri:attachment ri:filename="{filename}" />'
        f'</ac:image>'
    )


def embed_mermaid(mermaid_code, page_id, width=800, output_png=None):
    """Full pipeline: render mermaid to PNG and return Confluence snippet.

    Args:
        mermaid_code: Mermaid diagram code string.
        page_id: Confluence page ID (used for naming).
        width: Image width in pixels.
        output_png: Optional path for the PNG file. Auto-generated if None.

    Returns:
        Dict with keys: png_path, filename, storage_format, width.
    """
    if output_png is None:
        output_png = os.path.join(
            tempfile.gettempdir(),
            f"mermaid_{page_id}.png",
        )

    png_path = render_mermaid_to_png(mermaid_code, output_png, width=width)
    filename = os.path.basename(png_path)
    snippet = format_confluence_image_macro(filename, width=width)

    return {
        "png_path": png_path,
        "filename": filename,
        "storage_format": snippet,
        "width": width,
    }


def main():
    parser = argparse.ArgumentParser(
        description="Render mermaid diagrams and generate Confluence image macros.",
    )
    parser.add_argument(
        "--input", dest="input_file",
        help="Path to .mmd file (reads from stdin if not provided)",
    )
    parser.add_argument(
        "--page-id", required=True,
        help="Confluence page ID (used for output naming)",
    )
    parser.add_argument(
        "--width", type=int, default=800,
        help="Image width in pixels (default: 800)",
    )
    parser.add_argument(
        "--output", dest="output_file",
        help="Write storage format snippet to file instead of stdout",
    )
    parser.add_argument(
        "--output-png",
        help="Custom path for the rendered PNG file",
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Output full result as JSON instead of just the snippet",
    )

    args = parser.parse_args()

    try:
        mermaid_code = read_mermaid_input(args.input_file)
    except (FileNotFoundError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        result = embed_mermaid(
            mermaid_code,
            page_id=args.page_id,
            width=args.width,
            output_png=args.output_png,
        )
    except RuntimeError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        output = json.dumps(result, indent=2)
    else:
        output = result["storage_format"]

    if args.output_file:
        with open(args.output_file, "w") as f:
            f.write(output)
        print(f"Written to {args.output_file}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
