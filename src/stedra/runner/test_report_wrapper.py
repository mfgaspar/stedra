"""Command shims that request native machine-readable test reports."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path


def _real_executable(name: str) -> str | None:
    wrapper = Path(sys.argv[0]).resolve()
    for directory in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(directory or os.curdir) / name
        try:
            if candidate.is_file() and candidate.resolve() != wrapper:
                return str(candidate)
        except OSError:
            continue
    return shutil.which(name)


def _report_path(framework: str, suffix: str) -> str:
    directory = Path(os.environ["STEDRA_TEST_REPORT_DIR"])
    directory.mkdir(parents=True, exist_ok=True)
    return str(directory / f"{framework}-{os.getpid()}-{uuid.uuid4().hex}.{suffix}")


def _script_runner() -> str | None:
    try:
        package = json.loads(Path("package.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    scripts = package.get("scripts") if isinstance(package, dict) else None
    if not isinstance(scripts, dict):
        return None
    for script_name in ("test", "test:unit", "test:integration", "test:e2e"):
        script = scripts.get(script_name)
        if not isinstance(script, str):
            continue
        for framework in ("vitest", "jest", "mocha", "playwright", "cypress"):
            if framework in script:
                return framework
    return None


def _native_report_args(name: str, args: list[str]) -> tuple[list[str], str | None, bool]:
    """Return updated args, framework, and whether stdout is the native report stream."""
    report_dir = os.environ.get("STEDRA_TEST_REPORT_DIR")
    if not report_dir:
        return args, None, False
    executable = name.lower()
    if executable == "go" and args and args[0] == "test":
        if "-json" not in args:
            args.insert(1, "-json")
        return args, "go", True
    if executable in {"jest", "vitest"}:
        framework = executable
        if executable == "jest":
            if "--json" not in args:
                args.append("--json")
            if not any(argument.startswith("--outputFile") for argument in args):
                args.append(f"--outputFile={_report_path(framework, 'json')}")
        elif not any(argument.startswith("--reporter") for argument in args):
            args.extend(["--reporter=json", f"--outputFile={_report_path(framework, 'json')}"])
        return args, framework, False
    if executable == "mocha":
        if "--reporter" not in args and "-R" not in args:
            args.extend(["--reporter", "json"])
        return args, "mocha", True
    if executable == "playwright":
        if "--reporter" not in args:
            args.extend(["--reporter=json"])
        os.environ.setdefault("PLAYWRIGHT_JSON_OUTPUT_NAME", _report_path("playwright", "json"))
        return args, "playwright", False
    if executable == "cypress":
        if "--reporter" not in args:
            args.extend(["--reporter", "json"])
            args.extend(["--reporter-options", f"output={_report_path('cypress', 'json')}"])
        return args, "cypress", False
    if executable == "dotnet" and args and args[0] == "test":
        if "--logger" not in args and "--results-directory" not in args:
            report_dir = os.environ["STEDRA_TEST_REPORT_DIR"]
            args.extend(
                [
                    "--results-directory",
                    report_dir,
                    "--logger",
                    f"trx;LogFileName={Path(_report_path('dotnet', 'trx')).name}",
                ]
            )
        return args, ".NET", False
    if executable == "mvn" and "test" in args:
        if not any(argument.startswith("-Dsurefire.reportsDirectory=") for argument in args):
            maven_dir = Path(os.environ["STEDRA_TEST_REPORT_DIR"]) / "maven"
            maven_dir.mkdir(exist_ok=True)
            args.append(f"-Dsurefire.reportsDirectory={maven_dir}")
        return args, "Maven", False
    if executable == "gradle" and any(argument.endswith("test") for argument in args):
        root = Path(os.environ["STEDRA_TEST_REPORT_DIR"])
        gradle_dir = root / "gradle"
        gradle_dir.mkdir(exist_ok=True)
        init_script = root / "stedra-test-report.gradle"
        init_script.write_text(
            "allprojects {\n"
            "  tasks.withType(Test).configureEach {\n"
            "    reports.junitXml.outputLocation.set(\n"
            "      file(System.getenv('STEDRA_TEST_REPORT_DIR') + '/gradle'))\n"
            "  }\n"
            "}\n",
            encoding="utf-8",
        )
        args.extend(["--init-script", str(init_script)])
        return args, "Gradle", False
    if executable in {"nosetests", "nosetests3"}:
        if "--with-xunit" not in args:
            args.extend(["--with-xunit", f"--xunit-file={_report_path('nose', 'xml')}"])
        return args, "nose", False
    if executable in {"npm", "pnpm", "yarn", "bun"}:
        runner = _script_runner()
        is_test = bool(args) and (
            args[0].startswith("test")
            or (args[0] == "run" and len(args) > 1 and args[1].startswith("test"))
        )
        if not is_test or runner is None:
            return args, None, False
        separator = args.index("--") if "--" in args else None
        runner_args = args[separator + 1 :] if separator is not None else []
        options, _, _ = _native_report_args(runner, runner_args)
        if separator is not None:
            args[separator + 1 :] = options
        elif options:
            args.extend(["--", *options])
        return args, runner, False
    if executable in {"npx", "bunx"}:
        runner = next(
            (
                candidate
                for candidate in ("vitest", "jest", "mocha", "playwright", "cypress")
                if candidate in args
            ),
            None,
        )
        if runner:
            index = args.index(runner)
            options, _, _ = _native_report_args(runner, args[index + 1 :])
            args[index + 1 :] = options
            return args, runner, False
    return args, None, False


def main() -> int:
    name = Path(sys.argv[0]).name
    executable = _real_executable(name)
    if executable is None:
        print(f"Stedra report adapter could not locate {name}.", file=sys.stderr)
        return 127
    args, framework, stdout_report = _native_report_args(name, sys.argv[1:])
    if framework is None:
        return subprocess.call([executable, *args])
    if stdout_report:
        report_path = _report_path(framework, "jsonl")
        with subprocess.Popen(
            [executable, *args],
            stdout=subprocess.PIPE,
            stderr=None,
        ) as process:
            assert process.stdout is not None
            with Path(report_path).open("wb") as report_file:
                for line in process.stdout:
                    sys.stdout.buffer.write(line)
                    sys.stdout.buffer.flush()
                    report_file.write(line)
            return process.wait()
    result = subprocess.call([executable, *args])
    if name.lower() in {"jest", "vitest"}:
        for index, argument in enumerate(args):
            if argument.startswith("--outputFile="):
                source = Path(argument.split("=", maxsplit=1)[1])
            elif argument == "--outputFile" and index + 1 < len(args):
                source = Path(args[index + 1])
            else:
                continue
            report_root = Path(os.environ["STEDRA_TEST_REPORT_DIR"]).resolve()
            if source.is_file() and report_root not in source.resolve().parents:
                destination = Path(_report_path(framework, "json"))
                shutil.copyfile(source, destination)
            break
    return result
