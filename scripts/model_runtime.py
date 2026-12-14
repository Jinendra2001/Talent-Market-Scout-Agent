"""Install a pinned, checksummed llama.cpp runtime inside the ignored .scout directory."""

import argparse
import hashlib
import os
from pathlib import Path
import platform
import tarfile
import tempfile

import httpx

ROOT = Path(__file__).resolve().parents[1] / ".scout" / "runtime"
BUILD = "b13171"
RELEASE = f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/"
BINARIES = {
    ("Darwin", "arm64"): (
        "llama-b13171-bin-macos-arm64.tar.gz",
        "2aabc6be47f7287c30c734c6af2118a765b8e1db17bde84af3a34c134561d84b",
    ),
    ("Linux", "x86_64"): (
        "llama-b13171-bin-ubuntu-x64.tar.gz",
        "9dfd06783e12d2d03db426fa77497f380acea847b8b3ce1c24b9d6b11b401e9b",
    ),
}
MODELS = {
    "local": (
        "qwen2.5-3b",
        "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf",
        "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d",
    ),
    "compact": (
        "qwen2.5-0.5b",
        "https://huggingface.co/bartowski/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/Qwen2.5-0.5B-Instruct-Q3_K_S.gguf",
        "468787b643ef9081a75c6e7bd98da987f46583250248e0a0a7aca173308e8d34",
    ),
}


def verified_file(url, name, expected):
    path = ROOT / name
    if path.is_file():
        with path.open("rb") as src:
            if hashlib.file_digest(src, "sha256").hexdigest() == expected:
                return path
    print("Downloading", name, flush=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        target = Path(tmp) / "download"
        digest = hashlib.sha256()
        with httpx.stream("GET", url, follow_redirects=True, timeout=90) as response:
            response.raise_for_status()
            with target.open("wb") as dst:
                for chunk in response.iter_bytes(1024 * 1024):
                    digest.update(chunk)
                    dst.write(chunk)
        if digest.hexdigest() != expected:
            raise SystemExit(f"Checksum mismatch for {name}.")
        target.replace(path)
    return path


def prepare(profile):
    platform_key = (platform.system(), platform.machine().lower())
    if platform_key not in BINARIES:
        raise SystemExit(
            "The portable installer supports Apple Silicon macOS and x86-64 Linux. Use an OpenAI-compatible endpoint on other platforms."
        )
    ROOT.mkdir(parents=True, exist_ok=True)
    archive, digest = BINARIES[platform_key]
    src = verified_file(RELEASE + archive, archive, digest)
    binary = ROOT / f"llama-{BUILD}" / "llama-server"
    if not binary.is_file():
        with tarfile.open(src) as bundle:
            bundle.extractall(ROOT, filter="data")
    if not binary.is_file():
        raise SystemExit("The expected llama-server executable was absent from the archive.")
    alias, url, checksum = MODELS[profile]
    model = verified_file(url, alias + ".gguf", checksum)
    return binary, model, alias


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["prepare", "serve"])
    parser.add_argument("--profile", choices=MODELS, default="local")
    parser.add_argument("--port", type=int, default=8081)
    args = parser.parse_args()
    server, model, alias = prepare(args.profile)
    if args.action == "prepare":
        print("Verified", alias, "and llama.cpp", BUILD)
        return
    cmd = [
        str(server),
        "-m",
        str(model),
        "--alias",
        alias,
        "--host",
        "127.0.0.1",
        "--port",
        str(args.port),
        "--ctx-size",
        "4096" if args.profile == "compact" else "8192",
        "--parallel",
        "1",
        "--no-webui",
        "--jinja",
    ]
    if args.profile == "compact":
        cmd += [
            "--threads",
            "1",
            "--batch-size",
            "64",
            "--ubatch-size",
            "32",
            "--cache-ram",
            "0",
            "--no-warmup",
        ]
    else:
        cmd += ["--cache-ram", "256"]
    os.execv(server, cmd)


if __name__ == "__main__":
    main()
