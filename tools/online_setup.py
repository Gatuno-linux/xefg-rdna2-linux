"""Opt-in preparation for CachyOS. No network calls on import or inspection."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import urllib.request

import install as core
import prepare_local_deps as mfg

RUNTIME = ("https://github.com/Gatuno-linux/xefg-rdna2-linux/releases/download/v1.0.0/XeFG-runtime-6e4f2880e9bf.zip",
           "098a624105e0cb1b304eb236b6c0eaa5f6ce8cb6e7c148171a8430986e540846")
MFG = ("https://github.com/dashdogy/MFG-Unlocker/releases/download/v1.7.3/MFGUnlocker-v1.7.3.zip",
       mfg.EXPECTED_ZIP_SHA256)
INTEL = ("https://raw.githubusercontent.com/intel/xess/v3.0.2/bin/libxess_fg.dll",
         "ec5e0c65e075570c6ede72618bb666d0be0c2e10b2ea9762c0fe8cb8e375ab27")
HOST = ("https://github.com/optiscaler/OptiScaler-nightly/releases/download/nightly-20261229/"
        "OptiScaler_v10.0.1-pre1_20261229_17fca3b9.7z",
        "b07906223ca32e9f596ad7f9c6fb774484904080483234e12a0069ca12ce36b2")


def fetch(source, dest):
    url, digest = source
    print("Download:", url, flush=True)
    checksum = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=45) as stream, dest.open("xb") as output:
        if not stream.url.startswith("https://"):
            raise ValueError("Redirecionamento inseguro.")
        while chunk := stream.read(256 * 1024):
            if output.tell() + len(chunk) > 192 << 20:
                raise ValueError("Download excedeu o limite.")
            checksum.update(chunk)
            output.write(chunk)
    if checksum.hexdigest() != digest:
        raise ValueError("SHA-256 divergente: " + dest.name)
    return dest


def prepare_kit():
    kit = core.discover_personal_kit()
    if kit["available"]:
        return
    base = core._xdg("XDG_DATA_HOME", ".local/share") / "xefg-rdna2-rx6950xt-personal"
    releases = base / "releases"
    current = base / "current"
    if base.is_symlink() or releases.is_symlink() or os.path.lexists(current):
        raise ValueError("Kit local incompleto ou caminho inseguro. O conteúdo existente foi preservado.")
    releases.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=releases) as temp:
        work = Path(temp)
        stage = work / "edition"
        payload = stage / "kit/payload"
        deps = stage / "deps/xefg_mfg_programs"
        core.validate_zip_archive(fetch(RUNTIME, work / "runtime.zip"), payload)
        mfg.prepare_from_mfg_unlocker(fetch(MFG, work / "mfg.zip"), deps)
        path = payload / "manifest.json"
        data = json.loads(path.read_text())
        data["version"] = "1.0.0"
        data["edition"] = dict(id=core.PERSONAL_EDITION_ID, name=core.PERSONAL_EDITION_NAME,
                               version=data["version"], pe_build_id=data["build_id"], channel="public")
        for entry in data["files"]:
            if entry["source"] == "mfg_unlocker":
                entry["source"] = "deps"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2))
        manifest = core.load_payload_manifest(payload)
        core.validate_payload_tree(payload, manifest)
        core.validate_resolved_payload(core.resolve_payload_sources(manifest, payload, deps, None, work))
        final = releases / ("public-" + work.name)
        move_new(stage, final)
        try:
            current.symlink_to(final.relative_to(base))
        except OSError:
            shutil.rmtree(final)
            raise


def move_new(src, dest):
    # Linux renameat2(RENAME_NOREPLACE) also protects empty directories and broken links.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.renameat2(-100, os.fsencode(src), -100, os.fsencode(dest), 1):
        raise OSError(ctypes.get_errno(), "Não foi possível criar " + dest.name)


def check_empty_host(root):
    names = {p.name.casefold() for p in root.iterdir()}
    if not any(n.endswith(".exe") for n in names):
        raise ValueError("Escolha a pasta do executável .exe do jogo.")
    if names & {"optiscaler", "optiscaler.ini", "optiscaler.dll", "dxgi.dll", "libxess_fg.dll",
                "version.dll", "winmm.dll", "d3d12.dll", "winhttp.dll", "dbghelp.dll"}:
        raise ValueError("Há arquivos de outro carregador ou do OptiScaler. Nenhum será substituído.")


def stage_host(work):
    archive = fetch(HOST, work / "host.7z")
    subprocess.run(["7z", "x", "-y", "-o" + str(work), str(archive),
                    "OptiScaler", "OptiScaler.dll", "OptiScaler.ini", "Licenses"],
                   check=True, stdout=subprocess.DEVNULL, timeout=120)
    host = work / "OptiScaler"
    (work / "Licenses").rename(host / "Licenses")
    (work / "OptiScaler.dll").rename(work / "dxgi.dll")
    core.inspect_pe32plus(work / "dxgi.dll", "OptiScaler")
    core.validate_libxess(host / "libxess_fg.dll")
    ini = work / "OptiScaler.ini"
    raw = ini.read_bytes()
    for key, value in ((b"LoadAsiPlugins", b"true"), (b"FGInput", b"upscaler"),
                       (b"FGOutput", b"dlssg"), (b"FGNvngxReplacement", b"XeMFG XMX")):
        old = b"\n" + key + b"=auto"
        if raw.count(old) != 1:
            raise ValueError("Formato do OptiScaler.ini inesperado.")
        raw = raw.replace(old, b"\n" + key + b"=" + value)
    ini.write_bytes(raw)


def prepare(root, new_host=False):
    info = core.resolve_optiscaler_layout(root)
    if new_host:
        if info["layout"] != "missing" or not root.is_dir():
            raise ValueError("Pasta inválida ou OptiScaler já presente.")
        check_empty_host(root)
        target = root.resolve(strict=True)
    else:
        if info["layout"] not in ("flat", "split_subdir", "subdir") or not info["writable"]:
            raise ValueError("Escolha uma instalação válida e gravável do OptiScaler.")
        if info["libxess_status"] not in ("ok", "missing"):
            raise ValueError("XeSS existente incompatível. Nenhum arquivo foi substituído.")
        target = Path(info["effective_target_raw"])
    identity = target.stat()
    prepare_kit()
    if not new_host and info["libxess_status"] == "ok":
        return
    with tempfile.TemporaryDirectory(dir=target) as tmp:
        work = Path(tmp)
        if new_host:
            stage_host(work)
            check_empty_host(target)
            names = ["OptiScaler", "OptiScaler.ini", "dxgi.dll"]
        else:
            core.validate_libxess(fetch(INTEL, work / "libxess_fg.dll"))
            names = ["libxess_fg.dll"]
        if not os.path.samestat(identity, target.stat()):
            raise ValueError("Pasta de destino alterada.")
        moved = []
        try:
            for name in names:
                move_new(work / name, target / name)
                moved.append(name)
        except OSError:
            for name in reversed(moved):
                move_new(target / name, work / name)
            raise
    if new_host:
        print("Proton: WINEDLLOVERRIDES=dxgi=n,b %command%")
