# SPDX-License-Identifier: GPL-3.0-or-later
"""Diagnóstico somente leitura do handoff adaptativo opcional do vkd3d-proton.

Nunca aplica patches, não copia DLLs, não altera caches, Proton, jogos ou
perfis, e não executa o jogo.  Apenas lê cabeçalhos de cache vkd3d VKS4,
estatísticas de arquivos, o log recente do OptiScaler e o log opcional do
próprio handoff (quando XEFG_VKD3D_HANDOFF_LOG está definido).
"""
from __future__ import annotations

import csv
import hashlib
import os
import re
import struct
from pathlib import Path

KNOWN_GE_BUILD = 0x91320C71A02FCD80
KNOWN_GE_VERSION_MARKER = b"v3.2-1-g91320c71a-GE-Proton"
VKS4_MAGIC = 0x04534B56
MAX_LOG_TAIL = 256 * 1024
MAX_CACHE_PREFIXES = 32
SUPPORTED_MODES = {
    0: "0 (cego, teto fixo)",
    1: "1 (preditor EWMA sem histerese)",
    3: "3 (referência legada v1, limite de 32 engajamentos)",
    4: "4 (v2 por swapchain, confiança/grace/fault/rearme)",
}


def _home() -> Path:
    return Path(os.environ.get("HOME", str(Path.home())))


def _sanitize(text: str) -> str:
    home = str(_home())
    if home and home != "/":
        text = text.replace(home, "~")
    return text


def _path_display(path: Path) -> str:
    return _sanitize(str(path))


def _env_int(name: str, default: int) -> tuple[int, bool]:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default, True
    try:
        value = int(raw, 10)
    except ValueError:
        return default, False
    return value, True


def _parse_vks4_header(path: Path) -> dict:
    info: dict = {}
    try:
        with path.open("rb") as stream:
            header = stream.read(48)
    except OSError as exc:
        return {"error": _sanitize(str(exc))}
    if len(header) < 48:
        return {"error": "cabeçalho truncado"}
    magic, vendor, device, reserved, build, shader_key = struct.unpack_from("<IIIIQQ", header, 0)
    if magic != VKS4_MAGIC:
        return {"error": "formato desconhecido (não VKS4)"}
    info.update(
        format="VKS4",
        vendor_id=f"0x{vendor:04x}",
        device_id=f"0x{device:04x}",
        build=f"0x{build:016x}",
        shader_interface_key=f"0x{shader_key:016x}",
        known_ge_build=build == KNOWN_GE_BUILD,
    )
    return info


def _stat_cache_layer(path: Path) -> dict:
    entry = {"name": path.name, "path": _path_display(path)}
    try:
        st = path.stat()
    except OSError as exc:
        entry["error"] = _sanitize(str(exc))
        return entry
    entry["size"] = st.st_size
    if path.name.startswith("vkd3d-proton.cache"):
        entry["vkd3d"] = _parse_vks4_header(path)
    return entry


def _find_game_roots(game_dir: Path | None, candidates: list[dict]) -> list[Path]:
    roots: list[Path] = []
    seen = set()
    if game_dir is not None and game_dir.is_dir():
        roots.append(game_dir)
        seen.add(os.path.realpath(game_dir))
    for item in candidates:
        if not item.get("has_ini"):
            continue
        raw = item.get("path_obj")
        if raw is None:
            continue
        base = Path(raw)
        # OptiScaler root is usually <game>/OptiScaler; its parent is the game.
        for candidate in (base, base.parent):
            if candidate.is_dir() and os.path.realpath(candidate) not in seen:
                roots.append(candidate)
                seen.add(os.path.realpath(candidate))
    return roots[:4]


def _prefix_dirs() -> list[Path]:
    """Localiza prefixos Proton em bibliotecas Steam conhecidas, sem escrita."""
    home = _home()
    bases: list[Path] = []
    for raw in (
        home / ".steam/root",
        home / ".steam/steam",
        home / ".local/share/Steam",
        Path(os.environ.get("XDG_DATA_HOME", "")) / "Steam"
        if os.environ.get("XDG_DATA_HOME", "").startswith("/") else home / ".local/share/Steam",
        home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
        home / ".var/app/com.valvesoftware.Steam/.steam/steam",
    ):
        if raw.is_dir() and raw not in bases:
            bases.append(raw)
    prefixes: list[Path] = []
    seen = set()
    for base in bases:
        compat = base / "steamapps/compatdata"
        if not compat.is_dir():
            continue
        try:
            children = sorted(compat.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for child in children[:MAX_CACHE_PREFIXES]:
            pfx = child / "pfx"
            if pfx.is_dir() and os.path.realpath(pfx) not in seen:
                seen.add(os.path.realpath(pfx))
                prefixes.append(pfx)
    return prefixes[:MAX_CACHE_PREFIXES]


def _scan_cache_layers(game_roots: list[Path], inspect_user_prefixes: bool) -> dict:
    layers: dict = {
        "game_roots": [_path_display(root) for root in game_roots],
        "vkd3d_global": [],
        "psol": [],
        "xefg_pso_cache": [],
        "prefix_vkd3d_shadercache": [],
        "notes": [],
    }
    seen = set()

    def add(bucket: str, path: Path, stat_only: bool = False) -> None:
        key = (bucket, os.path.realpath(path))
        if key in seen:
            return
        seen.add(key)
        layers[bucket].append(_stat_cache_layer(path) if not stat_only else
                              {"name": path.name, "path": _path_display(path), "size": path.stat().st_size})

    for root in game_roots:
        for name in ("vkd3d-proton.cache", "vkd3d-proton.cache.write"):
            path = root / name
            if path.is_file() and not path.is_symlink():
                add("vkd3d_global", path)
        for path in sorted(root.glob("*.psol"))[:8]:
            if path.is_file() and not path.is_symlink():
                add("psol", path, stat_only=True)
        # Prefix passado diretamente como --game-dir (contém drive_c).
        if (root / "drive_c").is_dir():
            for pat, bucket in (
                ("drive_c/users/*/AppData/Local/SquareEnix/FINAL FANTASY XVI/*.psol", "psol"),
                ("drive_c/users/*/AppData/Local/dlssg-to-xefg/*.bin", "xefg_pso_cache"),
                ("shadercache/VKD3D_shader_cache/*.cache", "prefix_vkd3d_shadercache"),
            ):
                for path in sorted(root.glob(pat))[:8]:
                    if path.is_file() and not path.is_symlink():
                        add(bucket, path, stat_only=not path.name.startswith("vkd3d"))
    if inspect_user_prefixes:
        for pfx in _prefix_dirs():
            for pat, bucket in (
                ("drive_c/users/*/AppData/Local/SquareEnix/FINAL FANTASY XVI/*.psol", "psol"),
                ("drive_c/users/*/AppData/Local/dlssg-to-xefg/*.bin", "xefg_pso_cache"),
                ("shadercache/VKD3D_shader_cache/*.cache", "prefix_vkd3d_shadercache"),
            ):
                for path in sorted(pfx.glob(pat))[:8]:
                    if path.is_file() and not path.is_symlink():
                        add(bucket, path, stat_only=not path.name.startswith("vkd3d"))
    for bucket in ("vkd3d_global", "psol", "xefg_pso_cache", "prefix_vkd3d_shadercache"):
        if not layers[bucket]:
            layers["notes"].append(f"camada {bucket} não encontrada nos caminhos verificados")
    cache_read = {x["name"] for x in layers["vkd3d_global"]}
    if "vkd3d-proton.cache.write" in cache_read and "vkd3d-proton.cache" not in cache_read:
        layers["notes"].append("há cache global somente em .write; o próximo início pode promovê-lo a .cache")
    if layers["prefix_vkd3d_shadercache"]:
        layers["notes"].append(
            "shadercache do prefixo só é usado se VKD3D_SHADER_CACHE_PATH apontar para ele; "
            "sem a variável o vkd3d usa vkd3d-proton.cache no diretório atual do jogo")
    return layers


def _parse_game_log(game_roots: list[Path], candidates: list[dict]) -> dict:
    paths: list[Path] = []
    for item in candidates:
        raw = item.get("path_obj")
        if raw is None:
            continue
        p = Path(raw) / "custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.log"
        if p.is_file() and not p.is_symlink():
            paths.append(p)
    for root in game_roots:
        p = root / "OptiScaler/custom/XeMFG XMX/dlssg/dlssg_to_xefg_intel_is_better.log"
        if p.is_file() and not p.is_symlink():
            paths.append(p)
    result: dict = {"found": False, "paths": []}
    seen = set()
    for path in paths:
        real = os.path.realpath(path)
        if real in seen:
            continue
        seen.add(real)
        result["found"] = True
        result["paths"].append(_path_display(path))
        try:
            with path.open("rb") as stream:
                stream.seek(max(0, path.stat().st_size - MAX_LOG_TAIL))
                text = stream.read().decode("utf-8", "replace")
        except OSError:
            continue
        build = re.findall(r'programs_build\s+"state":"([^"]+)","id":"([^"]*)"', text)
        profile = re.findall(r'wmma_rdna2_profile\s+"requested_profile":"([^"]*)","effective_profile":"([^"]*)"'
                             r'(?:.*?"fallback_reason":"([^"]*)")?', text)
        latched = re.findall(r'wmma_rdna2_latched[^\n]*"profile":"([^"]*)"[^\n]*'
                             r'"official_hybrid7":(true|false)', text)
        dispatch = re.findall(r'wmma_rdna2_dispatch[^\n]*"official_hybrid7_executed":(true|false)'
                              r'[^\n]*"profile":"([^"]*)"', text)
        if build:
            result["programs_build_state"], result["programs_build_id"] = build[-1]
        if profile:
            result["requested_profile"], result["effective_profile"] = profile[-1][:2]
            if profile[-1][2]:
                result["fallback_reason"] = profile[-1][2]
        if latched:
            result["latched_profile"], result["official_hybrid7"] = latched[-1][0], latched[-1][1] == "true"
        if dispatch:
            result["last_dispatch_official_hybrid7"] = dispatch[-1][0] == "true"
            result["last_dispatch_profile"] = dispatch[-1][1]
        m = re.findall(r'wmma_rdna2_profile[^\n]*"w32_mask":"(0x[0-9A-Fa-f]+)"', text)
        if m:
            result["w32_mask"] = m[-1]
    return result


def _parse_handoff_log(path: Path) -> dict:
    out: dict = {"path": _path_display(path), "exists": False}
    if not path.is_file() or path.is_symlink():
        return out
    out["exists"] = True
    try:
        size = path.stat().st_size
        out["size"] = size
        with path.open("rb") as stream:
            head = stream.read(1024).decode("utf-8", "replace")
            stream.seek(max(0, size - 65536))
            tail = stream.read().decode("utf-8", "replace")
    except OSError as exc:
        out["error"] = _sanitize(str(exc))
        return out
    header_line = head.splitlines()[0] if head else ""
    lines = tail.splitlines()
    if size > 65536 and lines:
        lines = lines[1:]  # likely starts mid-row
    if "phase" in header_line and "t_ns" in header_line:
        out["format"] = "v2"
        rows = []
        for line in lines:
            parts = line.split(",")
            if len(parts) != 18:
                continue
            try:
                rows.append({
                    "t": int(parts[0]), "phase": int(parts[1]), "near": int(parts[2]),
                    "allow": int(parts[3]), "outcome": int(parts[13]),
                    "overshoot_us": float(parts[12]),
                })
            except ValueError:
                continue
        if rows:
            out["tail_rows"] = len(rows)
            out["last_phase"] = rows[-1]["phase"]
            out["tail_allows"] = sum(r["allow"] for r in rows)
            out["tail_waits"] = sum(1 for r in rows if r["outcome"] != 0)
            out["tail_timeouts"] = sum(1 for r in rows if r["outcome"] == 3)
            out["tail_engages"] = sum(int(line.split(",")[15]) for line in lines
                                      if len(line.split(",")) == 18 and line.split(",")[15].isdigit())
            out["tail_overshoot_max_us"] = max((r["overshoot_us"] for r in rows), default=0.0)
    elif "kind" in header_line and "overshoot_us" in header_line:
        out["format"] = "v1-audit"
        rows = []
        for line in lines:
            parts = line.split(",")
            if len(parts) >= 11 and parts[0] == "wait":
                try:
                    rows.append((float(parts[9]), int(parts[13])))
                except ValueError:
                    continue
        if rows:
            out["tail_rows"] = len(rows)
            out["tail_overshoot_max_us"] = max(x[0] for x in rows)
            out["tail_timeouts"] = sum(1 for x in rows if x[1] == 3)
    elif "t_ns" in header_line and "state" in header_line:
        out["format"] = "v1"
        states = []
        waits = 0
        for line in lines:
            parts = line.split(",")
            if len(parts) != 6:
                continue
            if parts[1].lstrip("-").isdigit():
                states.append(int(parts[1]))
                try:
                    if float(parts[4]) > 0:
                        waits += 1
                except ValueError:
                    pass
        if states:
            out["tail_rows"] = len(states)
            out["last_state"] = states[-1]
            out["tail_waits"] = waits
    else:
        out["format"] = "desconhecido"
    return out


def _handoff_environment() -> dict:
    us, us_ok = _env_int("XEFG_VKD3D_BLIT_HANDOFF_US", 0)
    mode, mode_ok = _env_int("XEFG_VKD3D_BLIT_HANDOFF_ADAPTIVE", 0)
    extra_names = (
        "XEFG_VKD3D_HANDOFF_MIN_SAMPLES", "XEFG_VKD3D_HANDOFF_OVERDUE_US",
        "XEFG_VKD3D_HANDOFF_FRAME_DIV", "XEFG_VKD3D_HANDOFF_ENGAGE_NEAR",
        "XEFG_VKD3D_HANDOFF_ENGAGE_WINDOW", "XEFG_VKD3D_HANDOFF_EXIT_QUIET",
        "XEFG_VKD3D_HANDOFF_FAULT_LIMIT", "XEFG_VKD3D_HANDOFF_FAULT_WINDOW",
        "XEFG_VKD3D_HANDOFF_FAULT_COOLDOWN",
    )
    extra = {}
    for name in extra_names:
        value, ok = _env_int(name, 0)
        if name in os.environ and ok:
            extra[name.replace("XEFG_VKD3D_HANDOFF_", "").lower()] = value
        elif name in os.environ:
            extra[name.replace("XEFG_VKD3D_HANDOFF_", "").lower()] = "inválido"
    valid = bool(us_ok and mode_ok and us >= 0 and mode in SUPPORTED_MODES)
    enabled = bool(valid and us > 0)
    reason = "desligado por padrão (XEFG_VKD3D_BLIT_HANDOFF_US ausente/0)" if us == 0 else ""
    if not us_ok or not mode_ok:
        reason = "valor de ambiente inválido"
    elif mode not in SUPPORTED_MODES:
        reason = f"ADAPTIVE={mode} não suportado; funcionalidade desligada (não cai em handoff cego)"
    elif us > 0 and valid:
        reason = "habilitado por ambiente; patch/DLL experimentais devem estar no runner isolado"
    log_raw = os.environ.get("XEFG_VKD3D_HANDOFF_LOG", "")
    result = {
        "env_us": us if us_ok else os.environ.get("XEFG_VKD3D_BLIT_HANDOFF_US"),
        "env_adaptive": mode if mode_ok else os.environ.get("XEFG_VKD3D_BLIT_HANDOFF_ADAPTIVE"),
        "mode": SUPPORTED_MODES.get(mode, str(mode)) if valid else "desligado/inválido",
        "enabled": enabled,
        "valid": valid,
        "reason": reason,
        "extra": extra,
    }
    if log_raw:
        result["log"] = _parse_handoff_log(Path(log_raw))
    else:
        result["log"] = {"exists": False, "note": "XEFG_VKD3D_HANDOFF_LOG não definido"}
    return result


def _proton_vkd3d_installs() -> list[dict]:
    bases: list[Path] = []
    for steam in (_home() / ".steam/root", _home() / ".steam/steam",
                  _home() / ".local/share/Steam",
                  _home() / ".var/app/com.valvesoftware.Steam/.local/share/Steam"):
        if not steam.is_dir():
            continue
        for sub in ("compatibilitytools.d", "steamapps/common"):
            base = steam / sub
            if not base.is_dir():
                continue
            try:
                children = sorted(base.iterdir(), key=lambda p: p.name.lower())
            except OSError:
                continue
            for child in children[:64]:
                if not child.is_dir():
                    continue
                if sub == "steamapps/common" and "proton" not in child.name.lower():
                    continue
                dll = child / "files/lib/wine/vkd3d-proton/x86_64-windows/d3d12core.dll"
                if dll.is_file() and not dll.is_symlink() and child not in bases:
                    bases.append(child)
    result = []
    for root in bases[:8]:
        dll = root / "files/lib/wine/vkd3d-proton/x86_64-windows/d3d12core.dll"
        try:
            data = dll.read_bytes()
        except OSError:
            continue
        result.append({
            "installation": _sanitize(root.name),
            "dll": _path_display(dll),
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
            "vkd3d_version_ge_marker": KNOWN_GE_VERSION_MARKER.decode() in data.decode("latin-1", "ignore"),
            "handoff_patch_installed": False,  # diagnóstico não instala; confirmação só em runtime/lab
        })
    return result


def build_handoff_report(game_dir: Path | None, candidates: list[dict]) -> dict:
    roots = _find_game_roots(game_dir, candidates)
    env = _handoff_environment()
    caches = _scan_cache_layers(roots, inspect_user_prefixes=True)
    glog = _parse_game_log(roots, candidates)
    builds = _proton_vkd3d_installs()
    ge_builds = [b for b in builds if b.get("vkd3d_version_ge_marker")]
    psol = caches.get("psol", [])
    vkd_globals = caches.get("vkd3d_global", [])
    global_known_ge = any(x.get("vkd3d", {}).get("known_ge_build") for x in vkd_globals)
    compat = {
        "known_ge_build_const": f"0x{KNOWN_GE_BUILD:016x}",
        "vkd3d_ge_dll_marker_found": bool(ge_builds),
        "global_cache_build_known_ge": global_known_ge if vkd_globals else None,
        "psol_found": bool(psol),
        "handoff_env_valid": env["valid"],
        "queue_topology": {
            "status": "runtime-only",
            "expected": "duas filas D3D12 DIRECT (render prioridade 0 e apresentação prioridade 100) "
                        "mapeadas na mesma VkQueue gráfica, com compute XeFG em família separada",
            "observed": "não inferido sem trace de runtime; confirmar com XEFG_VK_TRACE/laboratório",
        },
    }
    notes = []
    if psol and not vkd_globals:
        notes.append("PSOL presente e cache global vkd3d-proton.cache frio: estado onde o handoff adaptativo é necessário para uniformidade")
    if vkd_globals and global_known_ge:
        notes.append("cache global VKS4 com build GE conhecido; preservar o arquivo (não apagar caches do usuário)")
    if not env["enabled"]:
        notes.append("handoff opcional desligado; comportamento original do vkd3d/Proton preservado")
    if builds and not ge_builds:
        notes.append("nenhum d3d12core.dll com marcador GE-Proton conhecido foi identificado nos caminhos verificados")
    if not builds:
        notes.append("d3d12core.dll do Proton não foi localizado nos caminhos conhecidos; build só pode ser inferido pelo cabeçalho do cache")
    summary_bits = [
        f"modo={'ligado' if env['enabled'] else 'desligado'}",
        f"adapt={env['env_adaptive']} us={env['env_us']}",
        f"cache_global={len(vkd_globals)} psol={len(psol)}",
        f"build_ge={'sim' if (ge_builds or global_known_ge) else 'não/desconhecido'}",
        f"log={'sim' if env.get('log', {}).get('exists') else 'não'}",
    ]
    summary = "; ".join(summary_bits)
    return {
        "status": "diagnostic-only",
        "policy": "opcional, reversível e somente leitura; não instala DLL/patch nem altera Proton/jogo/caches",
        "summary": _sanitize(summary),
        "enabled": env["enabled"],
        "mode": env["mode"],
        "env": env,
        "cache_layers": caches,
        "game_log": glog,
        "vkd3d_proton": builds,
        "compatibility": compat,
        "notes": notes,
    }
