"""Deterministic Windows compiler preflight and SCons launcher for the colony Godot fork."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCHEMA = "colony.godot-windows-toolchain/v1"
RESERVED_SCONS_KEYS = frozenset({
    "platform",
    "use_mingw",
    "mingw_prefix",
    "arch",
    "msvc_version",
    "mssdk_version",
    "use_llvm",
})


class ToolchainError(RuntimeError):
    pass


def parse_env_dump(text: str) -> dict[str, str]:
    env: dict[str, str] = {}
    for raw in text.splitlines():
        if "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        key = key.strip()
        if key:
            env[key] = value
    return env


def env_value(env: dict[str, str], name: str, default: str = "") -> str:
    wanted = name.upper()
    for key, value in env.items():
        if key.upper() == wanted:
            return value
    return default


def validate_scons_args(args: list[str]) -> list[str]:
    cleaned = [arg for arg in args if arg != "--"]
    conflicts = []
    for arg in cleaned:
        if "=" not in arg:
            continue
        key = arg.split("=", 1)[0].strip().lower()
        if key in RESERVED_SCONS_KEYS:
            conflicts.append(key)
    if conflicts:
        names = ", ".join(sorted(set(conflicts)))
        raise ToolchainError("SCons arguments may not override validated toolchain selection: " + names)
    return cleaned


def vswhere_candidates(env: dict[str, str] | None = None) -> list[Path]:
    current_env = dict(os.environ) if env is None else env
    roots = []
    for key in ("ProgramFiles(x86)", "PROGRAMFILES(X86)"):
        value = env_value(current_env, key)
        if value:
            roots.append(Path(value))
    roots.append(Path(r"C:\Program Files (x86)"))
    result = []
    for root in roots:
        candidate = root / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        if candidate not in result:
            result.append(candidate)
    return result


def find_vswhere(env: dict[str, str] | None = None) -> Path | None:
    direct = shutil.which("vswhere.exe", path=env_value(dict(env or os.environ), "PATH"))
    if direct:
        return Path(direct)
    return next((p for p in vswhere_candidates(env) if p.is_file()), None)


def vsdevcmd_script(devcmd: Path) -> str:
    return f'@call "{devcmd}" -no_logo -arch=x64 -host_arch=x64\r\n@if errorlevel 1 exit /b %errorlevel%\r\n@set\r\n'


def scons_msvc_probe(env: dict[str, str]) -> tuple[bool, str]:
    """Run the exact SCons MSVC predicate used by Godot's Windows platform."""
    command = [
        sys.executable,
        "-c",
        (
            "import SCons;"
            "from SCons.Tool.MSCommon import msvc_exists;"
            "print(SCons.__version__);"
            "print('1' if msvc_exists() else '0')"
        ),
    ]
    completed = subprocess.run(command, capture_output=True, text=True, timeout=20, env=env)
    if completed.returncode != 0:
        detail = (completed.stderr.strip() or completed.stdout.strip())[-1200:]
        raise ToolchainError("SCons MSVC predicate probe failed" + (f": {detail}" if detail else ""))
    rows = [row.strip() for row in completed.stdout.splitlines() if row.strip()]
    if len(rows) < 2:
        raise ToolchainError(f"SCons MSVC predicate returned malformed output: {completed.stdout!r}")
    return rows[-1] == "1", rows[-2]


def discover_msvc(base_env: dict[str, str] | None = None) -> tuple[dict[str, str], dict[str, object]] | None:
    base_env = dict(os.environ if base_env is None else base_env)
    vswhere = find_vswhere(base_env)
    if vswhere is None:
        return None
    probe = subprocess.run(
        [
            str(vswhere),
            "-latest",
            "-products",
            "*",
            "-requires",
            "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
            "-property",
            "installationPath",
        ],
        capture_output=True,
        text=True,
        timeout=20,
        env=base_env,
    )
    install = probe.stdout.strip()
    if probe.returncode != 0 or not install:
        return None
    devcmd = Path(install) / "Common7" / "Tools" / "VsDevCmd.bat"
    if not devcmd.is_file():
        return None
    bootstrap_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".cmd", delete=False, encoding="utf-8", newline=""
        ) as bootstrap:
            bootstrap.write(vsdevcmd_script(devcmd))
            bootstrap_path = Path(bootstrap.name)
        loaded = subprocess.run(
            ["cmd.exe", "/d", "/c", str(bootstrap_path)],
            capture_output=True,
            text=True,
            timeout=45,
            env=base_env,
        )
    finally:
        if bootstrap_path is not None:
            bootstrap_path.unlink(missing_ok=True)
    if loaded.returncode != 0:
        detail = (loaded.stderr.strip() or loaded.stdout.strip())[-1200:]
        raise ToolchainError("VsDevCmd failed to initialize MSVC" + (f": {detail}" if detail else ""))
    env = parse_env_dump(loaded.stdout)
    cl = shutil.which("cl.exe", path=env_value(env, "PATH"))
    if not cl:
        raise ToolchainError("VsDevCmd completed but cl.exe is not on PATH")
    target = env_value(env, "VSCMD_ARG_TGT_ARCH").strip().lower()
    if target not in {"x64", "amd64", "x86_64"}:
        raise ToolchainError(f"VsDevCmd did not select an x64 target (VSCMD_ARG_TGT_ARCH={target!r})")
    scons_detected, scons_version = scons_msvc_probe(env)
    if not scons_detected:
        raise ToolchainError(f"SCons {scons_version} cannot detect Visual Studio even though cl.exe is present at {cl}")
    return env, {
        "toolchain": "msvc",
        "discovery": "vswhere+VsDevCmd+SCons.msvc_exists",
        "compiler": str(Path(cl)),
        "vs_installation": install,
        "vctools_install_dir": env_value(env, "VCToolsInstallDir") or None,
        "target": "x86_64-msvc",
        "scons_version": scons_version,
        "scons_msvc_exists": True,
    }


def _mingw_compiler(prefix: str, env: dict[str, str]) -> str | None:
    if prefix:
        bin_dir = Path(prefix) / "bin"
        for name in ("x86_64-w64-mingw32-gcc.exe", "gcc.exe"):
            candidate = bin_dir / name
            if candidate.is_file():
                return str(candidate)
        return None
    for name in ("x86_64-w64-mingw32-gcc.exe", "gcc.exe"):
        found = shutil.which(name, path=env_value(env, "PATH"))
        if found:
            return found
    return None


def validate_mingw_target(compiler: str, env: dict[str, str]) -> str:
    try:
        probe = subprocess.run(
            [compiler, "-dumpmachine"],
            capture_output=True,
            text=True,
            timeout=15,
            env=env,
        )
    except OSError as exc:
        raise ToolchainError(f"cannot execute MinGW compiler: {exc}") from exc
    target = probe.stdout.strip().lower()
    if probe.returncode != 0 or not target:
        raise ToolchainError("MinGW compiler did not report a target triple")
    if not (target.startswith("x86_64-") and "mingw32" in target):
        raise ToolchainError(f"MinGW compiler target is not x86_64-w64-mingw32 compatible: {target!r}")
    return target


def discover_mingw(
    base_env: dict[str, str] | None = None, prefix: str = ""
) -> tuple[dict[str, str], dict[str, object]] | None:
    env = dict(os.environ if base_env is None else base_env)
    prefix = prefix or env_value(env, "MINGW_PREFIX")
    if prefix:
        prefix = str(Path(prefix).expanduser().resolve())
    compiler = _mingw_compiler(prefix, env)
    if not compiler:
        return None
    target = validate_mingw_target(compiler, env)
    if prefix:
        env["MINGW_PREFIX"] = prefix
    return env, {
        "toolchain": "mingw",
        "discovery": "MINGW_PREFIX" if prefix else "PATH",
        "compiler": str(Path(compiler).resolve()),
        "mingw_prefix": prefix or None,
        "target": target,
    }


def select_toolchain(
    choice: str, base_env: dict[str, str] | None = None, mingw_prefix: str = ""
) -> tuple[dict[str, str], dict[str, object]]:
    errors = []
    if choice in ("auto", "msvc"):
        try:
            found = discover_msvc(base_env)
        except ToolchainError as exc:
            errors.append(str(exc))
            found = None
        if found:
            return found
        if choice == "msvc":
            raise ToolchainError("; ".join(errors) or "MSVC Build Tools not found through vswhere")
    if choice in ("auto", "mingw"):
        found = discover_mingw(base_env, mingw_prefix)
        if found:
            return found
        if choice == "mingw":
            raise ToolchainError("MinGW compiler not found; set --mingw-prefix or MINGW_PREFIX")
    raise ToolchainError("; ".join(errors) or "No valid MSVC or MinGW x86_64 compiler was discovered")


def scons_command(
    scons_args: list[str], toolchain: str, mingw_prefix: str = ""
) -> list[str]:
    if importlib.util.find_spec("SCons") is None:
        raise ToolchainError("Python module SCons is not installed in this interpreter")
    cleaned = validate_scons_args(scons_args)
    # Command-line selections outrank custom.py/profile defaults. The build
    # must use the compiler family and prefix that preflight actually proved.
    args = ["platform=windows", "arch=x86_64", "use_llvm=no"]
    if toolchain == "mingw":
        args.append("use_mingw=yes")
        if mingw_prefix:
            args.append("mingw_prefix=" + str(Path(mingw_prefix).resolve()))
    else:
        args.append("use_mingw=no")
    args.extend(cleaned)
    return [sys.executable, "-m", "SCons", *args]


def write_receipt(path: Path | None, receipt: dict[str, object]) -> None:
    if path is None:
        return
    path = path.resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as out:
            out.write(json.dumps(receipt, sort_keys=True) + "\n")
    except FileExistsError as exc:
        raise ToolchainError(f"receipt path already exists: {path}") from exc


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--toolchain", choices=("auto", "msvc", "mingw"), default="auto")
    parser.add_argument("--mingw-prefix", default="")
    parser.add_argument("--probe-only", action="store_true")
    parser.add_argument("--receipt", type=Path)
    parser.add_argument(
        "scons_args",
        nargs=argparse.REMAINDER,
        help="SCons key=value arguments after --, e.g. target=editor dev_build=yes tests=no",
    )
    args = parser.parse_args(argv)
    if os.name != "nt":
        parser.error("this launcher is for native Windows builds")
    try:
        cleaned_scons_args = validate_scons_args(args.scons_args)
        env, details = select_toolchain(args.toolchain, dict(os.environ), args.mingw_prefix)
        receipt = {
            "schema": SCHEMA,
            "platform": "windows",
            "arch": "x86_64",
            "toolchain": details,
            "probe_only": bool(args.probe_only),
            "attestation": False,
        }
        toolchain_name = details.get("toolchain")
        if not isinstance(toolchain_name, str):
            raise ToolchainError("selected toolchain receipt is missing a string toolchain name")
        command = None if args.probe_only else scons_command(
            cleaned_scons_args,
            toolchain_name,
            str(details.get("mingw_prefix") or ""),
        )
        receipt["scons_command"] = command
        print("GODOT_WINDOWS_TOOLCHAIN " + json.dumps(receipt, sort_keys=True), flush=True)
        write_receipt(args.receipt, receipt)
        if args.probe_only:
            return 0
        if command is None:
            raise ToolchainError("internal error: SCons command missing outside probe-only mode")
        completed = subprocess.run(command, cwd=Path(__file__).resolve().parents[2], env=env)
        return completed.returncode
    except ToolchainError as exc:
        print(f"GODOT_WINDOWS_TOOLCHAIN_ERROR {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
