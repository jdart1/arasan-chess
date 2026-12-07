#!/usr/bin/env python3
"""Integration checks for the classical evaluation JSON command.

Run from repository root:
    python3 tests/test_evaljson.py

Build the non-NNUE engine first:
    make -C src clean
    make -C src NNUE= SYZYGY_TBS= -j2

Only Python standard-library modules are required.
"""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "bin" / "arasanx-64"
PREFIX = "ARASAN_EVAL_JSON "
PHASES = ("mid", "end", "any")
SIDES = ("white", "black")
STAGES = ("material", "endgame", "positional", "threats", "pawns")

POSITIONS = {
    "starting": "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
    "italian": "r1bqk1nr/pppp1ppp/2n5/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4",
    "material_imbalance": "4k3/pp3ppp/8/8/8/8/PP3PPP/3RK3 w - - 0 1",
    "endgame": "8/5pk1/6p1/8/4P3/6P1/5PK1/8 w - - 0 1",
}


def run_command(command, fen):
    with tempfile.TemporaryDirectory() as tmp:
        fen_path = Path(tmp) / "position.fen"
        fen_path.write_text(fen + "\n", encoding="utf-8")
        proc = subprocess.run(
            [str(ENGINE)],
            input=f"xboard\n{command} {fen_path}\nquit\n",
            text=True,
            capture_output=True,
            timeout=30,
            cwd=ROOT,
            check=True,
        )
        return proc.stdout


def evaluate(fen):
    lines = [
        line.removeprefix(PREFIX)
        for line in run_command("evaljson", fen).splitlines()
        if line.startswith(PREFIX)
    ]
    if len(lines) != 1:
        raise AssertionError(f"Expected exactly one JSON report, found {len(lines)}")
    return json.loads(lines[0])


class EvaluationJSONTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not ENGINE.is_file():
            raise unittest.SkipTest(f"Build the engine first: missing {ENGINE}")

    def test_stage_totals_reconcile(self):
        for name, fen in POSITIONS.items():
            with self.subTest(position=name):
                report = evaluate(fen)
                self.assertEqual(report["version"], 1)
                self.assertEqual(report["scoreUnits"], "arasan_internal")
                self.assertEqual(report["scorePerspective"], "side_to_move")
                self.assertFalse(report["fromBitbase"])
                for side in SIDES:
                    for phase in PHASES:
                        total = sum(
                            report["stages"][stage][side][phase]
                            for stage in STAGES
                        )
                        self.assertEqual(
                            total, report["stages"]["total"][side][phase],
                            f"{name}: {side} {phase}",
                        )

    def test_side_to_move_reverses_static_score(self):
        # A static evaluation should change sign if only the turn changes.
        # Avoid positions where special rules depend on the side to move.
        fen = POSITIONS["italian"]
        fields = fen.split()
        white = evaluate(fen)["scoreRaw"]
        fields[1] = "b"
        black = evaluate(" ".join(fields))["scoreRaw"]
        self.assertEqual(white, -black)

    def test_formatted_legacy_score_matches_report(self):
        # 'eval' prints the original classical static evaluation in pawn
        # units (first score is for the unflipped position). It may print
        # diagnostics before that line when EVAL_DEBUG is enabled.
        for name, fen in POSITIONS.items():
            with self.subTest(position=name):
                report = evaluate(fen)
                output = run_command("eval", fen)
                values = re.findall(r"(?<![\w.])[+-]\d+\.\d{2}(?!\d)", output)
                self.assertGreaterEqual(
                    len(values), 1,
                    f"No formatted legacy score for {name}: {output[-500:]}",
                )
                legacy_pawns = float(values[0].strip())
                self.assertAlmostEqual(
                    report["scoreRaw"] / 128.0,
                    legacy_pawns,
                    delta=0.011,
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
