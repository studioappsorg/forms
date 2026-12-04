// Gets a checkout ready for development, and does nothing when it already is.
// VS Code runs this before every debug session ("dev: prepare"), so a fresh clone
// only needs F5. It works on Windows, macOS and Linux.
//
//   1. Creates .venv with Python 3.12 or newer, if it isn't there.
//   2. Installs the server into it (pip install -e "server[dev]") when pyproject.toml has changed.
//   3. Installs the web app's packages (npm ci) when package-lock.json has changed.
//
// Run it by hand with: node scripts/dev-setup.mjs   (add --force to reinstall everything)

import { spawnSync } from "node:child_process";
import { existsSync, readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { createHash } from "node:crypto";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const windows = process.platform === "win32";
const force = process.argv.includes("--force");
const venv = join(root, ".venv");
const venvPython = windows ? join(venv, "Scripts", "python.exe") : join(venv, "bin", "python");
const stamps = join(root, ".venv", ".dev-setup");

function run(command, args, cwd = root) {
  console.log(`> ${command} ${args.join(" ")}`);
  const [line, extra] = commandLine(command, args);
  const result = windows
    ? spawnSync(line, { cwd, stdio: "inherit", ...extra })
    : spawnSync(command, args, { cwd, stdio: "inherit" });
  if (result.status !== 0) {
    console.error(`\n✘ [ERROR] "${command} ${args.join(" ")}" failed.`);
    if (windows) {
      console.error(
        "If it says a file is in use (EPERM, EBUSY, WinError 32 or Access is denied), an earlier\n" +
          "FormStudio or web: watch is still running: stop the debug session, close the old\n" +
          "terminals (Terminal → Kill All Terminals), then press F5 again.",
      );
    }
    process.exit(result.status ?? 1);
  }
}

// On Windows, npm (npm.cmd) and the py launcher need a shell. Node warns when arguments are
// passed alongside shell: true, so there the whole command goes as one quoted string.
function commandLine(command, args) {
  const quote = (part) => (/[\s"]/.test(part) ? `"${part.replaceAll('"', '\\"')}"` : part);
  return [[command, ...args].map(quote).join(" "), { shell: true }];
}

function hash(file) {
  return createHash("sha256").update(readFileSync(file)).digest("hex");
}

function changed(name, file) {
  const stamp = join(stamps, name);
  return force || !existsSync(stamp) || readFileSync(stamp, "utf8") !== hash(file);
}

function remember(name, file) {
  mkdirSync(stamps, { recursive: true });
  writeFileSync(join(stamps, name), hash(file));
}

// A Python 3.12+ to build the virtual environment with.
function findPython() {
  const candidates = windows
    ? [["py", ["-3.14"]], ["py", ["-3.13"]], ["py", ["-3.12"]], ["py", ["-3"]], ["python", []]]
    : [["python3.14", []], ["python3.13", []], ["python3.12", []], ["python3", []], ["python", []]];
  for (const [command, args] of candidates) {
    const probeArgs = [...args, "-c", "import sys; print(sys.version_info >= (3, 12))"];
    const [line, extra] = commandLine(command, probeArgs);
    const probe = windows
      ? spawnSync(line, { encoding: "utf8", ...extra })
      : spawnSync(command, probeArgs, { encoding: "utf8" });
    if (probe.status === 0 && probe.stdout.trim() === "True") return [command, args];
  }
  console.error("✘ [ERROR] Python 3.12 or newer wasn't found. Install it from https://www.python.org/downloads/");
  process.exit(1);
}

// 1. The virtual environment.
if (!existsSync(venvPython)) {
  const [python, args] = findPython();
  console.log("Creating .venv …");
  run(python, [...args, "-m", "venv", ".venv"]);
  run(venvPython, ["-m", "pip", "install", "--upgrade", "pip", "--quiet"]);
}

// 2. The server and its development tools (ruff, mypy, pytest).
const pyproject = join(root, "server", "pyproject.toml");
if (changed("server", pyproject)) {
  console.log("Installing the server …");
  run(venvPython, ["-m", "pip", "install", "-e", "server[dev]"]);
  remember("server", pyproject);
}

// 3. The web app's packages.
const lock = join(root, "web", "package-lock.json");
if (!existsSync(join(root, "web", "node_modules")) || changed("web", lock)) {
  console.log("Installing the web app's packages …");
  run("npm", ["ci"], join(root, "web"));
  remember("web", lock);
}

console.log("✔ Ready to develop.");
