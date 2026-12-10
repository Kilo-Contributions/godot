"""Pure regression tests for colony_windows_build.py; no compiler installation required."""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "colony_windows_build.py"
spec = importlib.util.spec_from_file_location("colony_windows_build", SCRIPT)
mod = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(mod)


def test_parse_env_dump_preserves_equals_in_values():
    row = mod.parse_env_dump("PATH=C:\\A;C:\\B\nTOKEN=a=b=c\nNOPE\n")
    assert row["PATH"] == "C:\\A;C:\\B"
    assert row["TOKEN"] == "a=b=c"
    assert "NOPE" not in row


def test_env_value_is_case_insensitive():
    assert mod.env_value({"Path": "A"}, "PATH") == "A"
    assert mod.env_value({"VCTOOLSINSTALLDIR": "B"}, "VCToolsInstallDir") == "B"
    assert mod.env_value({}, "PATH", "fallback") == "fallback"


def test_vswhere_candidates_are_deterministic():
    rows = mod.vswhere_candidates({"ProgramFiles(x86)": r"D:\PF86", "PATH": ""})
    assert rows[0] == Path(r"D:\PF86") / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    assert len(rows) == len(set(rows))


def test_vsdevcmd_bootstrap_quotes_spaced_path():
    path = Path(r"C:\\Program Files\\Microsoft Visual Studio\\Common7\\Tools\\VsDevCmd.bat")
    text = mod.vsdevcmd_script(path)
    assert text.startswith('@call "C:\\Program Files\\Microsoft Visual Studio')
    assert "-arch=x64 -host_arch=x64" in text
    assert "errorlevel 1" in text
    assert text.endswith("@set\r\n")


def test_mingw_prefix_compiler_selection(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    compiler = bin_dir / "x86_64-w64-mingw32-gcc.exe"
    compiler.write_bytes(b"fixture")
    found = mod._mingw_compiler(str(tmp_path), {"PATH": ""})
    assert found == str(compiler)


def test_scons_command_selects_toolchain(monkeypatch):
    monkeypatch.setattr(mod.importlib.util, "find_spec", lambda name: object())
    msvc = mod.scons_command(["target=editor", "dev_build=yes"], "msvc")
    mingw = mod.scons_command(["target=editor"], "mingw")
    assert msvc[-4:] == ["platform=windows", "use_mingw=no", "target=editor", "dev_build=yes"]
    assert mingw[-3:] == ["platform=windows", "use_mingw=yes", "target=editor"]


def test_receipt_is_exclusive(tmp_path):
    path = tmp_path / "receipt.json"
    mod.write_receipt(path, {"schema": mod.SCHEMA})
    assert path.read_text(encoding="utf-8").endswith("\n")
    try:
        mod.write_receipt(path, {"schema": mod.SCHEMA})
    except mod.ToolchainError:
        pass
    else:
        raise AssertionError("existing receipt must be rejected")
