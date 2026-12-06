"""Prepare the per-user SteamOS desktop entry and its optional Qt runtime."""

import json
from pathlib import Path
import re
from shutil import rmtree
import subprocess
import sys
from tempfile import NamedTemporaryFile
import time
from urllib.request import urlopen
import venv


ROOT = Path(__file__).resolve().parents[1]
APP_ID = "io.github.miaoluoyuanlina.NeriPlayerDecky"
MANAGED = "X-NeriPlayer-Decky=true"


def report(label, received=0, total=0):
    print(json.dumps({"label": label, "received": received, "total": total}), flush=True)


def download_bootstrap(target):
    label = "正在下载 Python 安装工具"
    report(label)
    with urlopen("https://bootstrap.pypa.io/get-pip.py", timeout=60) as response:
        total = int(response.headers.get("Content-Length") or 0)
        received = 0
        last = 0
        while chunk := response.read(65536):
            target.write(chunk)
            received += len(chunk)
            if time.monotonic() - last > 0.2:
                report(label, received, total)
                last = time.monotonic()
        if total and received != total:
            raise OSError("Incomplete bootstrap download")
        target.flush()
        report(label, received, total)


def install_packages(pip):
    report("正在检查 Qt 播放组件")
    help_text = subprocess.check_output([*pip, "install", "--help"], text=True, errors="replace")
    # Older system venvs may ship pip without machine-readable byte counters.
    mode = "raw" if re.search(r"\bon,\s*off,\s*raw\b", help_text) else "off"
    command = [*pip, "install", "--no-input", "--no-cache-dir", "--timeout", "60", "--retries", "1",
               "--only-binary=:all:", "--progress-bar", mode, "-r", ROOT / "desktop/requirements.txt"]
    label = "正在下载 Qt 播放组件"
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, errors="replace") as process:
        for line in process.stdout:
            line = line.strip()
            if line.startswith(("Downloading ", "Resuming download ")):
                # Never send arbitrary pip diagnostics, index URLs or credentials to the UI.
                name = re.search(r"\b(PySide6(?:[_-](?:Addons|Essentials))?|shiboken6)-\d", line, re.I)
                label = "正在下载 " + (name[1].replace("_", " ") if name else "Qt 播放组件")
                report(label)
            elif progress := re.fullmatch(r"Progress (\d+) of (\d+)", line):
                report(label, int(progress[1]), int(progress[2]))
            elif line.startswith("Installing collected packages"):
                report("正在安装 Qt 播放组件")
            elif "Retrying (" in line:
                report("下载中断，正在重试")
        if process.wait():
            raise subprocess.CalledProcessError(process.returncode, command)


def install_runtime(directory):
    report("正在准备桌面运行环境")
    python = directory / "bin/python"
    if not python.is_file():
        venv.EnvBuilder(with_pip=False).create(directory)
    pip = [python, "-m", "pip", "--disable-pip-version-check"]
    if subprocess.run([*pip, "--version"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode:
        report("正在准备 Python 安装工具")
        result = subprocess.run([python, "-m", "ensurepip"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if result.returncode:
            with NamedTemporaryFile(suffix=".py", dir=directory.parent) as bootstrap:
                download_bootstrap(bootstrap)
                report("正在安装 Python 工具")
                subprocess.run([python, bootstrap.name, "--disable-pip-version-check", "--no-cache-dir",
                                "--timeout", "60"], stdout=subprocess.DEVNULL, check=True)
    install_packages(pip)
    report("正在验证音频和托盘组件")
    subprocess.run([python, "-c", "from PySide6.QtWidgets import QSystemTrayIcon; "
                    "from PySide6.QtMultimedia import QMediaPlayer, QAudioBufferOutput"],
                   stdout=subprocess.DEVNULL, check=True)
    return python


def exec_arg(value):
    # Desktop entry strings are unescaped before the Exec command is parsed.
    escaped = str(value).replace("%", "%%").translate(str.maketrans({
        "\\": r"\\\\", '"': r'\\"', "$": r"\\$", "`": r"\\`",
    }))
    return '"' + escaped + '"'


def write_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temporary:
        source = Path(temporary.name)
        try:
            temporary.write(data)
            temporary.close()
            source.replace(path)
        finally:
            source.unlink(missing_ok=True)


def configure(action, data_dir, autostart, relay_settings):
    launcher = data_dir / "applications" / f"{APP_ID}.desktop"
    app_data = data_dir / "neriplayer-desktop"
    user_settings = autostart.parent.parent / APP_ID
    icon = data_dir / "icons/hicolor/scalable/apps" / f"{APP_ID}.svg"
    if action in ("disable", "uninstall"):
        autostart.unlink(missing_ok=True)
        if launcher.is_file() and MANAGED in launcher.read_text(encoding="utf-8", errors="replace").splitlines():
            launcher.unlink()
        if action == "uninstall" and not (app_data / "desktop/player.py").is_file():
            # Removing the autostart entry asks the managed player to exit and release its lock.
            deadline = time.monotonic() + 2.7
            while (user_settings / "instance.lock").is_file() and time.monotonic() < deadline:
                time.sleep(0.05)
            icon.unlink(missing_ok=True)
            for directory in (app_data, user_settings):
                if directory.is_symlink():
                    directory.unlink()
                elif directory.is_dir():
                    rmtree(directory)
        return
    if action != "enable":
        raise ValueError("Unknown desktop support action")

    python = install_runtime(app_data / "venv")
    report("正在添加 KDE 托盘启动项")
    write_file(icon, (ROOT / "src/assets/neriplayer-logo.svg").read_bytes().replace(b"currentColor", b"#83e6bf"))
    command = " ".join(map(exec_arg, (python, ROOT / "desktop/player.py", "--managed", autostart,
                                     "--relay-settings", relay_settings)))
    header = f"""[Desktop Entry]
Type=Application
Name=NeriPlayer
Name[zh_CN]=音理音理!
Comment=Play music from a NeriPlayer relay
Icon={APP_ID}
StartupWMClass={APP_ID}
Terminal=false
{MANAGED}
"""
    write_file(launcher, (header + f"Exec={command}\nCategories=AudioVideo;Audio;Player;\n").encode())
    write_file(autostart, (header + f"Exec={command} --tray\nOnlyShowIn=KDE;\n").encode())


if __name__ == "__main__":
    configure(sys.argv[1], *map(Path, sys.argv[2:]))
