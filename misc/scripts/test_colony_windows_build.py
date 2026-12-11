"""Pure regression tests for colony_windows_build.py; no compiler installation required."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "colony_windows_build.py"
spec = importlib.util.spec_from_file_location("colony_windows_build", SCRIPT)
assert spec is not None
assert spec.loader is not None
mod = importlib.util.module_from_spec(spec)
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


def test_scons_selection_overrides_are_rejected():
    for arg in (
        "platform=linuxbsd",
        "use_mingw=no",
        "mingw_prefix=C:\\other",
        "arch=x86_32",
        "msvc_version=14.3",
        "mssdk_version=10.0",
        "use_llvm=yes",
    ):
        try:
            mod.validate_scons_args(["target=editor", arg])
        except mod.ToolchainError:
            pass
        else:
            raise AssertionError(f"selection override was accepted: {arg}")
    assert mod.validate_scons_args(["--", "target=editor", "dev_build=yes"]) == ["target=editor", "dev_build=yes"]


def test_mingw_target_must_be_x86_64_windows(monkeypatch):
    monkeypatch.setattr(
        mod.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout="x86_64-w64-mingw32\n"),
    )
    assert mod.validate_mingw_target("gcc.exe", {"PATH": ""}) == "x86_64-w64-mingw32"
    monkeypatch.setattr(
        mod.subprocess,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=0, stdout="i686-w64-mingw32\n"),
    )
    try:
        mod.validate_mingw_target("gcc.exe", {"PATH": ""})
    except mod.ToolchainError:
        pass
    else:
        raise AssertionError("32-bit MinGW target must be rejected")


def test_relative_mingw_prefix_is_resolved_before_export(tmp_path, monkeypatch):
    prefix = tmp_path / "toolchain"
    (prefix / "bin").mkdir(parents=True)
    compiler = prefix / "bin" / "x86_64-w64-mingw32-gcc.exe"
    compiler.write_bytes(b"fixture")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(mod, "validate_mingw_target", lambda compiler, env: "x86_64-w64-mingw32")
    env, details = mod.discover_mingw({"PATH": ""}, "toolchain")
    assert Path(env["MINGW_PREFIX"]).is_absolute()
    assert env["MINGW_PREFIX"] == str(prefix.resolve())
    assert details["mingw_prefix"] == str(prefix.resolve())
    assert details["target"] == "x86_64-w64-mingw32"


def test_vswhere_candidates_are_deterministic():
    rows = mod.vswhere_candidates({"ProgramFiles(x86)": r"D:\PF86", "PATH": ""})
    assert rows[0] == Path(r"D:\PF86") / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    assert len(rows) == len(set(rows))


def test_vsdevcmd_bootstrap_quotes_spaced_path():
    path = Path(r"C:\Program Files\Microsoft Visual Studio\Common7\Tools\VsDevCmd.bat")
    text = mod.vsdevcmd_script(path)
    assert text.startswith('@call "C:\\Program Files\\Microsoft Visual Studio')
    assert "-arch=x64 -host_arch=x64" in text
    assert "errorlevel 1" in text
    assert text.endswith("@set\r\n")


def test_scons_msvc_probe_parses_engine_predicate(monkeypatch):
    class Completed:
        returncode = 0
        stdout = "4.10.1\n1\n"
        stderr = ""

    monkeypatch.setattr(mod.subprocess, "run", lambda *args, **kwargs: Completed())
    found, version = mod.scons_msvc_probe({"PATH": "fixture"})
    assert found is True
    assert version == "4.10.1"


def test_scons_msvc_probe_rejects_false_predicate(monkeypatch):
    class Completed:
        returncode = 0
        stdout = "4.10.1\n0\n"
        stderr = ""

    monkeypatch.setattr(mod.subprocess, "run", lambda *args, **kwargs: Completed())
    found, version = mod.scons_msvc_probe({"PATH": "fixture"})
    assert found is False
    assert version == "4.10.1"


def test_mingw_prefix_compiler_selection(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    compiler = bin_dir / "x86_64-w64-mingw32-gcc.exe"
    compiler.write_bytes(b"fixture")
    found = mod._mingw_compiler(str(tmp_path), {"PATH": ""})
    assert found == str(compiler)


def test_scons_command_selects_toolchain(monkeypatch, tmp_path):
    monkeypatch.setattr(mod.importlib.util, "find_spec", lambda name: object())
    msvc = mod.scons_command(["target=editor", "dev_build=yes"], "msvc")
    prefix = tmp_path / "mingw"
    mingw = mod.scons_command(["target=editor"], "mingw", str(prefix))
    assert msvc[-6:] == [
        "platform=windows", "arch=x86_64", "use_llvm=no",
        "use_mingw=no", "target=editor", "dev_build=yes"
    ]
    assert mingw[-6:] == [
        "platform=windows", "arch=x86_64", "use_llvm=no",
        "use_mingw=yes", "mingw_prefix=" + str(prefix.resolve()), "target=editor"
    ]


def test_validated_selection_outranks_profile_defaults(monkeypatch, tmp_path):
    monkeypatch.setattr(mod.importlib.util, "find_spec", lambda name: object())
    prefix = tmp_path / "validated-mingw"
    cmd = mod.scons_command(["profile=custom.py", "target=editor"], "mingw", str(prefix))
    assert "use_llvm=no" in cmd
    assert "use_mingw=yes" in cmd
    assert "mingw_prefix=" + str(prefix.resolve()) in cmd
    assert cmd.index("use_llvm=no") < cmd.index("profile=custom.py")
    assert cmd.index("use_mingw=yes") < cmd.index("profile=custom.py")
    assert cmd.index("mingw_prefix=" + str(prefix.resolve())) < cmd.index("profile=custom.py")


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
