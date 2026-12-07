from pathlib import Path
import tempfile
import unittest

from deck_maker import compiler
from deck_maker.exceptions import AppError


class CompilerTests(unittest.TestCase):
    def setUp(self):
        self.sample = (Path(__file__).resolve().parent.parent / "frontend" / "public" / "sample.tex").read_text()

    def test_beamer_source_cleaning(self):
        clean = compiler.beamer_source(f"```latex\n{self.sample}\n```")
        self.assertEqual(clean, self.sample.strip())

    def test_beamer_source_invalid_types(self):
        for bad in (None, 123, [], {}):
            with self.assertRaises(AppError) as ctx:
                compiler.beamer_source(bad)
            self.assertEqual(ctx.exception.status, 400)

    def test_beamer_source_invalid_documents(self):
        cases = [
            "",
            "   ",
            r"\documentclass{article}\begin{document}Hello\end{document}",
            r"\documentclass{beamer}\begin{center}Hello\end{center}",
        ]
        for bad in cases:
            with self.assertRaises(AppError) as ctx:
                compiler.beamer_source(bad)
            self.assertEqual(ctx.exception.status, 422)

    def test_beamer_source_too_large(self):
        large = r"\documentclass{beamer}\begin{document}" + ("x" * (compiler.MAX_SOURCE + 1)) + r"\end{document}"
        with self.assertRaises(AppError) as ctx:
            compiler.beamer_source(large)
        self.assertEqual(ctx.exception.status, 413)

    def test_missing_image_unwraps_columns(self):
        frame = (r"\begin{columns}[T]" "\n" r"\column{0.6\textwidth}" "\n" r"\begin{itemize}\item Text\end{itemize}"
                 "\n" r"\column{0.36\textwidth}" "\n" r"\centering" "\n% image: wind turbine\n"
                 r"\includegraphics[width=\textwidth]{img2}" "\n" r"\end{columns}")
        kept = compiler.drop_missing_graphics(frame, {"img2.jpg"})
        self.assertEqual(kept, frame)
        dropped = compiler.drop_missing_graphics(frame, set())
        self.assertNotIn("columns", dropped)
        self.assertNotIn("includegraphics", dropped)
        self.assertIn(r"\item Text", dropped)

    def test_compiler_message_extraction(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = Path(tmpdir) / "main.log"
            log_file.write_text("Some prelude\n! Undefined control sequence.\nl.15 \\badcmd\nMore info")
            msg = compiler.compiler_message(log_file, "fallback")
            self.assertIn("Undefined control sequence", msg)

    def test_compiler_message_fallback(self):
        log_file = Path("/nonexistent/path/main.log")
        msg = compiler.compiler_message(log_file, "my fallback error")
        self.assertIn("my fallback error", msg)

    def test_compiler_message_omits_memory_statistics(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = Path(tmpdir) / "main.log"
            log_file.write_text("main.tex:158: Missing $ inserted.\n"
                                "<inserted text> $\nl.158 \\end{frame}\n"
                                "Here is how much of TeX's memory you used:\n21930 strings\n")
            message = compiler.compiler_message(log_file, "fallback")
            self.assertIn("Missing $ inserted", message)
            self.assertIn(r"\end{frame}", message)
            self.assertNotIn("21930", message)
            self.assertNotIn("memory", message)


if __name__ == "__main__":
    unittest.main()
