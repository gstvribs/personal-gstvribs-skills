#!/usr/bin/env python3
"""Unit tests for mermaid_embedder.py"""

import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch, call

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import mermaid_embedder


# --- Tests: read_mermaid_input ---

class TestReadMermaidInput(unittest.TestCase):

    def test_reads_from_file(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".mmd", delete=False) as f:
            f.write("flowchart LR\n    A --> B\n")
            f.flush()
            result = mermaid_embedder.read_mermaid_input(f.name)
        self.assertEqual(result, "flowchart LR\n    A --> B")
        os.unlink(f.name)

    def test_reads_from_stdin(self):
        with patch("sys.stdin", io.StringIO("graph TD; A-->B")):
            result = mermaid_embedder.read_mermaid_input(None)
        self.assertEqual(result, "graph TD; A-->B")

    def test_raises_on_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            mermaid_embedder.read_mermaid_input("/nonexistent/file.mmd")

    def test_raises_on_empty_input(self):
        with patch("sys.stdin", io.StringIO("")):
            with self.assertRaises(ValueError) as ctx:
                mermaid_embedder.read_mermaid_input(None)
            self.assertIn("empty", str(ctx.exception))

    def test_raises_on_whitespace_only_input(self):
        with patch("sys.stdin", io.StringIO("   \n  \n  ")):
            with self.assertRaises(ValueError):
                mermaid_embedder.read_mermaid_input(None)

    def test_strips_whitespace(self):
        with patch("sys.stdin", io.StringIO("\n  graph TD\n  A-->B\n  ")):
            result = mermaid_embedder.read_mermaid_input(None)
        self.assertEqual(result, "graph TD\n  A-->B")


# --- Tests: format_confluence_image_macro ---

class TestFormatConfluenceImageMacro(unittest.TestCase):

    def test_basic_macro(self):
        snippet = mermaid_embedder.format_confluence_image_macro("diagram.png")
        self.assertIn("ri:filename=\"diagram.png\"", snippet)
        self.assertIn("<ac:image>", snippet)
        self.assertIn("</ac:image>", snippet)
        self.assertNotIn("ac:parameter", snippet)

    def test_macro_with_width(self):
        snippet = mermaid_embedder.format_confluence_image_macro("diagram.png", width=600)
        self.assertIn('ac:name="width"', snippet)
        self.assertIn("600", snippet)
        self.assertIn("ri:filename=\"diagram.png\"", snippet)

    def test_no_width_when_none(self):
        snippet = mermaid_embedder.format_confluence_image_macro("img.png", width=None)
        self.assertNotIn("width", snippet)

    def test_no_width_when_zero(self):
        snippet = mermaid_embedder.format_confluence_image_macro("img.png", width=0)
        self.assertNotIn("ac:parameter", snippet)

    def test_special_characters_in_filename(self):
        snippet = mermaid_embedder.format_confluence_image_macro("my diagram (v2).png")
        self.assertIn("my diagram (v2).png", snippet)


# --- Tests: _convert_svg_to_png ---

class TestConvertSvgToPng(unittest.TestCase):

    @patch("mermaid_embedder.cairosvg", create=True)
    def test_success_with_cairosvg(self, mock_cairo):
        mock_cairo.svg2png = MagicMock()
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
            png_path = f.name
            f.write(b"fake png")

        try:
            # Need to patch the import inside the function
            with patch.dict("sys.modules", {"cairosvg": mock_cairo}):
                result = mermaid_embedder._convert_svg_to_png("/tmp/test.svg", png_path, 800)
            self.assertTrue(result)
        finally:
            os.unlink(png_path)

    def test_returns_false_when_cairosvg_missing(self):
        with patch.dict("sys.modules", {"cairosvg": None}):
            # Force ImportError
            with patch("builtins.__import__", side_effect=ImportError("no cairosvg")):
                result = mermaid_embedder._convert_svg_to_png("/tmp/test.svg", "/tmp/out.png", 800)
        self.assertFalse(result)


# --- Tests: render_mermaid_to_png ---

class TestRenderMermaidToPng(unittest.TestCase):

    @patch("mermaid_embedder._convert_svg_to_png", return_value=True)
    @patch("mermaid_embedder.shutil.which", return_value="/usr/bin/mmdr")
    @patch("mermaid_embedder.subprocess.run")
    def test_mmdr_svg_then_cairosvg(self, mock_run, mock_which, mock_convert):
        mock_run.return_value = MagicMock(returncode=0)
        output_path = os.path.join(tempfile.gettempdir(), "test_output.png")

        # Create a fake SVG file that mmdr would produce
        with patch("os.path.isfile", return_value=True):
            result = mermaid_embedder.render_mermaid_to_png(
                "graph TD; A-->B", output_path
            )

        self.assertEqual(result, output_path)
        mock_which.assert_called_once_with("mmdr")

    @patch("mermaid_embedder.shutil.which", return_value=None)
    def test_raises_when_no_mmdr(self, mock_which):
        with self.assertRaises(RuntimeError) as ctx:
            mermaid_embedder.render_mermaid_to_png(
                "graph TD; A-->B", "/tmp/out.png"
            )
        self.assertIn("mmdr", str(ctx.exception))
        self.assertIn("mmdc", str(ctx.exception))

    @patch("mermaid_embedder.shutil.which",
           side_effect=lambda name: "/usr/bin/mmdc" if name == "mmdc" else None)
    @patch("mermaid_embedder.subprocess.run")
    def test_falls_back_to_mmdc(self, mock_run, mock_which):
        mock_run.return_value = MagicMock(returncode=0)
        output_path = os.path.join(tempfile.gettempdir(), "test_output.png")

        with patch("os.path.isfile", return_value=True):
            result = mermaid_embedder.render_mermaid_to_png(
                "graph TD; A-->B", output_path, width=640
            )

        self.assertEqual(result, output_path)
        cmd = mock_run.call_args[0][0]
        self.assertEqual(cmd[0], "/usr/bin/mmdc")
        self.assertEqual(cmd[cmd.index("-o") + 1], output_path)
        self.assertEqual(cmd[cmd.index("-w") + 1], "640")

    @patch("mermaid_embedder._convert_svg_to_png", return_value=False)
    @patch("mermaid_embedder.shutil.which", return_value="/usr/bin/mmdr")
    @patch("mermaid_embedder.subprocess.run")
    def test_falls_back_to_mmdr_png(self, mock_run, mock_which, mock_convert):
        mock_run.return_value = MagicMock(returncode=0)
        output_path = os.path.join(tempfile.gettempdir(), "test_output.png")

        with patch("os.path.isfile") as mock_isfile:
            # SVG exists, but cairosvg fails. PNG output exists.
            mock_isfile.side_effect = lambda p: True
            result = mermaid_embedder.render_mermaid_to_png(
                "graph TD; A-->B", output_path
            )

        self.assertEqual(result, output_path)


# --- Tests: embed_mermaid ---

class TestEmbedMermaid(unittest.TestCase):

    @patch("mermaid_embedder.render_mermaid_to_png")
    def test_returns_full_result(self, mock_render):
        png_path = "/tmp/mermaid_12345.png"
        mock_render.return_value = png_path

        result = mermaid_embedder.embed_mermaid(
            "graph TD; A-->B", page_id="12345", width=600,
        )

        self.assertEqual(result["png_path"], png_path)
        self.assertEqual(result["filename"], "mermaid_12345.png")
        self.assertEqual(result["width"], 600)
        self.assertIn("ac:image", result["storage_format"])
        self.assertIn("mermaid_12345.png", result["storage_format"])

    @patch("mermaid_embedder.render_mermaid_to_png")
    def test_custom_output_png(self, mock_render):
        custom_path = "/tmp/custom_diagram.png"
        mock_render.return_value = custom_path

        result = mermaid_embedder.embed_mermaid(
            "graph LR; X-->Y", page_id="999", output_png=custom_path,
        )

        mock_render.assert_called_once_with(
            "graph LR; X-->Y", custom_path, width=800,
        )
        self.assertEqual(result["filename"], "custom_diagram.png")

    @patch("mermaid_embedder.render_mermaid_to_png")
    def test_default_output_path_uses_page_id(self, mock_render):
        mock_render.return_value = os.path.join(tempfile.gettempdir(), "mermaid_42.png")

        mermaid_embedder.embed_mermaid("graph TD; A-->B", page_id="42")

        call_args = mock_render.call_args
        self.assertIn("mermaid_42.png", call_args[0][1])


# --- Tests: CLI ---

class TestCLI(unittest.TestCase):

    @patch("mermaid_embedder.embed_mermaid")
    @patch("mermaid_embedder.read_mermaid_input", return_value="graph TD; A-->B")
    def test_json_output(self, mock_read, mock_embed):
        mock_embed.return_value = {
            "png_path": "/tmp/test.png",
            "filename": "test.png",
            "storage_format": "<ac:image>...</ac:image>",
            "width": 800,
        }

        with patch("sys.argv", ["mermaid_embedder.py", "--page-id", "123", "--json"]):
            with patch("builtins.print") as mock_print:
                mermaid_embedder.main()

        output = mock_print.call_args[0][0]
        parsed = json.loads(output)
        self.assertEqual(parsed["filename"], "test.png")

    @patch("mermaid_embedder.embed_mermaid")
    @patch("mermaid_embedder.read_mermaid_input", return_value="graph TD; A-->B")
    def test_snippet_output(self, mock_read, mock_embed):
        mock_embed.return_value = {
            "png_path": "/tmp/test.png",
            "filename": "test.png",
            "storage_format": "<ac:image><ri:attachment ri:filename=\"test.png\" /></ac:image>",
            "width": 800,
        }

        with patch("sys.argv", ["mermaid_embedder.py", "--page-id", "123"]):
            with patch("builtins.print") as mock_print:
                mermaid_embedder.main()

        output = mock_print.call_args[0][0]
        self.assertIn("ac:image", output)
        self.assertNotIn("png_path", output)

    @patch("mermaid_embedder.read_mermaid_input", side_effect=FileNotFoundError("not found"))
    def test_exits_on_missing_file(self, mock_read):
        with patch("sys.argv", ["mermaid_embedder.py", "--page-id", "123", "--input", "/bad"]):
            with self.assertRaises(SystemExit) as ctx:
                mermaid_embedder.main()
            self.assertEqual(ctx.exception.code, 1)

    @patch("mermaid_embedder.read_mermaid_input", return_value="graph TD; A-->B")
    @patch("mermaid_embedder.embed_mermaid", side_effect=RuntimeError("render failed"))
    def test_exits_on_render_failure(self, mock_embed, mock_read):
        with patch("sys.argv", ["mermaid_embedder.py", "--page-id", "123"]):
            with self.assertRaises(SystemExit) as ctx:
                mermaid_embedder.main()
            self.assertEqual(ctx.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
