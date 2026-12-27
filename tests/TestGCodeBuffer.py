from pathlib import Path
import subprocess
import sys

from scripts.check_gcode_buffer import Command


def test_dwell_time_in_seconds():
    for text, seconds in [("G4 P250", 0.25), ("G4 P0", 0.0), ("G4", 0.0)]:
        command = Command(text)
        command.parse()
        assert command.estimated_exec_time == seconds


def test_dwell_does_not_consume_later_commands(tmp_path):
    source = tmp_path / "test.gcode"
    result = tmp_path / "annotated.gcode"
    source.write_text("G4 P1500\nG4 P500\nG4 P125\n")
    script = Path(__file__).resolve().parents[1] / "scripts" / "check_gcode_buffer.py"

    subprocess.run([sys.executable, str(script), str(source), str(result)], check = True)

    assert result.read_text().endswith(";---TOTAL ESTIMATED TIME:2.125")


def test_report_zero_duration_burst_after_dwell(tmp_path):
    source = tmp_path / "test.gcode"
    source.write_text("G4 P1500\n" + "G4 P0\n" * 16)
    script = Path(__file__).resolve().parents[1] / "scripts" / "check_gcode_buffer.py"

    report = subprocess.check_output([sys.executable, str(script), str(source)], text = True)

    assert "from line 1 to 16, code count = 16" in report
    assert "Total predicted number of buffer underruns: 1" in report
