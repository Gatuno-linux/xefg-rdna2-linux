#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Instalador Linux/Proton do XeFG RDNA 2 para OptiScaler.

A ferramenta é somente biblioteca padrão, fala português do Brasil nas
mensagens de operação e nunca baixa componentes.  Ela valida o OptiScaler, o
runtime externo libxess_fg.dll e um pacote de payload local (diretório ou ZIP),
instala de forma transacional dentro do diretório do OptiScaler, registra o
manifesto local, verifica, atualiza, faz rollback e desinstala sem remover
arquivos de terceiros.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as _dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[1]
if str(REPO / "tools") not in sys.path:
    sys.path.insert(0, str(REPO / "tools"))

import prepare_local_deps as _prep  # noqa: E402
import handoff_diag as _handoff  # noqa: E402

VERSION = "0.2.0-rdna2"
TOOL_NAME = "XeFG RDNA 2 Linux installer"
PERSONAL_EDITION_ID = "rx6950xt-personal"
PERSONAL_EDITION_NAME = "XeFG RDNA 2 Linux — RX 6950 XT Personal Edition"
PERSONAL_EDITION_PUBLIC_VERSION = "1.0"
PERSONAL_EDITION_TOOLS_VERSION = "1.0.0"
PERSONAL_EDITION_VERSION = "1.0-rc3"
PERSONAL_EDITION_PE_BUILD_ID = "rc3rx6950"
MANIFEST_SCHEMA = 1
STATE_SCHEMA = 1
JOURNAL_SCHEMA = 2
SUPPORTED_JOURNAL_SCHEMAS = (1, 2)
STATE_DIR_NAME = ".xefg-rdna2"
PROVIDER_PREFIX = "custom/XeMFG XMX/dlssg"
PROVIDER_REL = f"{PROVIDER_PREFIX}/dlssg_to_xefg_intel_is_better.dll"
LOADER_REL = "plugins/dlssg_to_xefg_loader.asi"
BUILD_ID_REL = f"{PROVIDER_PREFIX}/xefg_mfg_programs/build_id.txt"
PROGRAMS_PREFIX = f"{PROVIDER_PREFIX}/xefg_mfg_programs/"
REQUIRED_ROLES = {
    "provider_dll": PROVIDER_REL,
    "loader_asi": LOADER_REL,
    "build_id": BUILD_ID_REL,
}
VALID_ROLES = set(REQUIRED_ROLES) | {
    "asset", "license", "notice", "program", "program_manifest",
    "vulkan_manifest", "wmma_manifest", "coopmat_manifest", "readme",
}
VALID_CATEGORIES = {"A", "B", "C", "D", "E"}
VALID_SOURCES = {"payload", "deps", "mfg_unlocker"}
MAX_MANIFEST_BYTES = 4 << 20
MAX_PAYLOAD_FILE_BYTES = 512 << 20
MAX_PAYLOAD_TOTAL_BYTES = 1 << 30
MAX_PAYLOAD_FILES = 5000
MAX_ZIP_TOTAL_BYTES = 1 << 30
MAX_ZIP_FILES = 5000
FREE_SPACE_MARGIN = 16 << 20

BUILD_ID_RE = re.compile(r"^([0-9a-f]{12}|[a-z][a-z0-9_-]{5,31})$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
TXID_RE = re.compile(r"^[0-9a-f]{12,32}$")
PROG_KEY_RE = re.compile(r"^[0-9]{4,24}$")

REFERENCE_GPU = ("1002", "73a5")
EXPERIMENTAL_RX6000 = {"73af", "73bf", "73df", "73e0", "73ef", "73ff", "7424", "743f"}
# RuntimeLayout.h kKnownFgBuilds: PE TimeDateStamp and SizeOfImage.
XESS_BUILDS = {
    "1.3.1.78": (0x69CB0F4D, 0x15ED000),
    "1.3.4.95": (0x6A95ED0F, 0x15D7000),
}


class DistError(Exception):
    """Erro de validação ou operação com mensagem acionável."""


def _failpoint(stage: str) -> None:
    """Test-only hook (no-op in production; never controlled by env vars)."""
    _ = stage
    return None


# ---------------------------------------------------------------------------
# Comparador de versões de conteúdo e classificador único de transição (P0-B)
# ---------------------------------------------------------------------------

_CONTENT_VER_RE = re.compile(
    r"^([0-9]+)\.([0-9]+)(?:\.([0-9]+))?"
    r"(?:(?:-|\.)(alpha|beta|rc)([0-9]+)|-(rdna2|adopted))?"
    r"(?:\+[A-Za-z0-9._-]+)?$",
    re.IGNORECASE,
)

_STAGE_RANK = {
    "adopted": 0,
    "alpha": 1,
    "beta": 2,
    "rc": 3,
    "final": 4,
}


def parse_content_version(raw: object) -> tuple[int, int, int, int, int] | None:
    """Parse a product content version into a strictly comparable numeric tuple.

    Normalization documented:
      - 1.0 == 1.0.0 -> (1, 0, 0, 4, 0)
      - 1.0-rc1 < 1.0-rc2 < 1.0-rc9 < 1.0-rc10 < 1.0 == 1.0.0 < 1.0.1 < 1.1 < 1.10
      - 0.0.0-adopted -> (0, 0, 0, 0, 0)
      - 0.2.0-rdna2 < 0.2.1-rdna2 < 1.0-rc1
      - +buildmeta is ignored for ordering (never breaks equality of 1.0.0+a == 1.0.0+b)
      - Unrecognized / ambiguous strings return None (conservative block).
    """
    if not isinstance(raw, str) or not VERSION_RE.fullmatch(raw):
        return None
    m = _CONTENT_VER_RE.fullmatch(raw)
    if not m:
        return None
    major = int(m.group(1), 10)
    minor = int(m.group(2), 10)
    patch = int(m.group(3), 10) if m.group(3) is not None else 0
    pre_kind = m.group(4)
    pre_num = m.group(5)
    flavor = m.group(6)
    if pre_kind is not None:
        return (major, minor, patch, _STAGE_RANK[pre_kind.lower()], int(pre_num, 10))
    if flavor is not None and flavor.lower() == "adopted":
        return (major, minor, patch, _STAGE_RANK["adopted"], 0)
    return (major, minor, patch, _STAGE_RANK["final"], 0)


def compare_content_versions(a: object, b: object) -> int | None:
    """Return -1 if a < b, 0 if a == b, +1 if a > b, or None if either is unorderable."""
    pa = parse_content_version(a)
    pb = parse_content_version(b)
    if pa is None or pb is None:
        return None
    if pa < pb:
        return -1
    if pa > pb:
        return 1
    return 0


def _files_content_identical(state_files: dict, target_files: dict | list) -> bool:
    if isinstance(target_files, list):
        tgt_map = {e["path"]: (e["size"], e["sha256"]) for e in target_files if isinstance(e, dict) and "path" in e}
    elif isinstance(target_files, dict):
        tgt_map = {k: (v["size"], v["sha256"]) for k, v in target_files.items() if isinstance(v, dict)}
    else:
        return False
    st_map = {k: (v["size"], v["sha256"]) for k, v in state_files.items() if isinstance(v, dict)}
    return st_map == tgt_map


def classify_transition(installed_state: dict | None, target_manifest: dict | None) -> dict:
    """Single source of truth classifying a state -> manifest version/content transition.

    Never compares version strings lexically and never orders build_ids.
    """
    if target_manifest is None:
        return {
            "code": "no_kit",
            "allow_install": False,
            "allow_update": False,
            "allow_repair": False,
            "reason_pt": "Nenhum kit disponível para comparação.",
            "reason_en": "No kit available for comparison.",
            "installed_version": installed_state.get("version") if installed_state else None,
            "installed_build_id": installed_state.get("build_id") if installed_state else None,
            "available_version": None,
            "available_build_id": None,
        }

    tgt_ver = target_manifest.get("version")
    tgt_build = target_manifest.get("build_id")
    tgt_ed = (target_manifest.get("edition") or {}).get("id") if isinstance(target_manifest.get("edition"), dict) else None

    if installed_state is None:
        tgt_parsed = parse_content_version(tgt_ver)
        if tgt_parsed is None:
            return {
                "code": "unknown_version",
                "allow_install": False,
                "allow_update": False,
                "allow_repair": False,
                "reason_pt": f"Versão do pacote não reconhecida ({tgt_ver}); bloqueado por segurança.",
                "reason_en": f"Unrecognized package version ({tgt_ver}); blocked for safety.",
                "installed_version": None,
                "installed_build_id": None,
                "available_version": tgt_ver,
                "available_build_id": tgt_build,
            }
        return {
            "code": "absent",
            "allow_install": True,
            "allow_update": False,
            "allow_repair": False,
            "reason_pt": "Pronto para instalar.",
            "reason_en": "Ready to install.",
            "installed_version": None,
            "installed_build_id": None,
            "available_version": tgt_ver,
            "available_build_id": tgt_build,
        }

    inst_ver = installed_state.get("version")
    inst_build = installed_state.get("build_id")
    inst_ed = (installed_state.get("edition") or {}).get("id") if isinstance(installed_state.get("edition"), dict) else None
    base = {
        "installed_version": inst_ver,
        "installed_build_id": inst_build,
        "available_version": tgt_ver,
        "available_build_id": tgt_build,
    }

    if inst_ed and tgt_ed and inst_ed != tgt_ed:
        return {
            **base,
            "code": "incompatible_edition",
            "allow_install": False,
            "allow_update": False,
            "allow_repair": False,
            "reason_pt": f"Edição incompatível (instalada: {inst_ed}, kit: {tgt_ed}).",
            "reason_en": f"Incompatible edition (installed: {inst_ed}, kit: {tgt_ed}).",
        }

    target_files = target_manifest.get("_by_path") or target_manifest.get("files") or []
    same_files = _files_content_identical(installed_state.get("files", {}), target_files)
    same_build = (
        isinstance(inst_build, str) and bool(BUILD_ID_RE.fullmatch(inst_build))
        and isinstance(tgt_build, str) and bool(BUILD_ID_RE.fullmatch(tgt_build))
        and inst_build == tgt_build
    )
    cmp_ver = compare_content_versions(inst_ver, tgt_ver)

    if cmp_ver is None:
        return {
            **base,
            "code": "unknown_version",
            "allow_install": False,
            "allow_update": False,
            "allow_repair": False,
            "reason_pt": f"Versão não ordenável ({inst_ver} vs {tgt_ver}); bloqueado por segurança.",
            "reason_en": f"Unorderable version ({inst_ver} vs {tgt_ver}); blocked for safety.",
        }

    if cmp_ver > 0:
        # Installed version is strictly newer than available target -> downgrade blocked even if files match.
        return {
            **base,
            "code": "downgrade",
            "allow_install": False,
            "allow_update": False,
            "allow_repair": False,
            "reason_pt": "O kit disponível é anterior à versão instalada",
            "reason_en": "Available kit is older than the installed version",
        }

    # Identical managed files and valid PE build (same version or packaging-only bump) -> idempotent.
    if same_build and same_files:
        return {
            **base,
            "code": "identical",
            "allow_install": False,
            "allow_update": False,
            "allow_repair": True,
            "reason_pt": "Já está atualizado",
            "reason_en": "Already up to date",
        }

    # Same valid build_id with ANY managed-file divergence (path, size or SHA-256) -> block even if version is higher.
    if same_build and not same_files:
        return {
            **base,
            "code": "divergent_content",
            "allow_install": False,
            "allow_update": False,
            "allow_repair": False,
            "reason_pt": "Mesmo build com conteúdo divergente; verifique antes de prosseguir",
            "reason_en": "Same build with divergent content; investigate before proceeding",
        }

    if cmp_ver == 0:
        return {
            **base,
            "code": "same_version_different_build",
            "allow_install": False,
            "allow_update": False,
            "allow_repair": False,
            "reason_pt": "Build diferente na mesma versão",
            "reason_en": "Different build of the same version",
        }

    # cmp_ver < 0: target version is strictly higher than installed version.
    return {
        **base,
        "code": "upgrade",
        "allow_install": False,
        "allow_update": True,
        "allow_repair": True,
        "reason_pt": f"Atualização disponível ({inst_ver} → {tgt_ver})",
        "reason_en": f"Update available ({inst_ver} → {tgt_ver})",
    }


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def home_dir() -> Path:
    return Path(os.environ.get("HOME", str(Path.home())))


def display_path(path: Path | str) -> str:
    text = str(path)
    home = str(home_dir())
    if text == home:
        return "~"
    if text.startswith(home + os.sep):
        return "~" + text[len(home):]
    return text


def sanitize_text(text: str) -> str:
    home = str(home_dir())
    if home and home != "/":
        text = text.replace(home, "~")
    return text


_INI_SETTINGS_SECTIONS = {
    "framegen": {"overlap", "ftinput"},
    "dlssg": {"overrideinterpolationcount", "interpolationcount"},
    "xefg": {"interpolationcount"},
    "v-sync": {"vulkanpresentmode", "vsyncthroughvulkan"},
    "nvngxfg": {"upgradeswapchain"},
    "framerate": {"frameratelimit"},
}


def read_optiscaler_settings(ini: Path) -> dict[str, str]:
    """Lê somente chaves conhecidas de OptiScaler.ini; nunca escreve no arquivo."""
    try:
        if ini.is_symlink() or not ini.is_file():
            return {}
        with ini.open("r", encoding="utf-8", errors="replace") as handle:
            data = handle.read(512 * 1024)
    except OSError:
        return {}
    section = ""
    values: dict[str, str] = {}
    for raw in data.splitlines():
        line = raw.strip()
        header = re.fullmatch(r"\[([^\]]+)\]", line)
        if header:
            section = header.group(1).strip().lower()
            continue
        if line.startswith((";", "#")) or "=" not in line:
            continue
        wanted = _INI_SETTINGS_SECTIONS.get(section)
        if not wanted:
            continue
        key, _, value = line.partition("=")
        key = key.strip().lower()
        if key not in wanted or f"{section}.{key}" in values:
            continue
        value = value.split(";", 1)[0].split("#", 1)[0].strip()
        if value:
            values[f"{section}.{key}"] = sanitize_text(value)[:64]
    return values


def read_framegen_overlap(ini: Path) -> str | None:
    """Lê somente [FrameGen] Overlap de OptiScaler.ini, sem escrever nada."""
    return read_optiscaler_settings(ini).get("framegen.overlap")


def _ini_int(value: object) -> int | None:
    if not isinstance(value, str) or not re.fullmatch(r"\d+", value.strip()):
        return None
    return int(value.strip(), 10)


def derive_fg_multiplier(settings: dict[str, str]) -> tuple[int | None, str | None]:
    """Deriva o multiplicador (2×, 3×...) das chaves conhecidas do OptiScaler."""
    for key, maximum in (("dlssg.overrideinterpolationcount", 5),
                         ("dlssg.interpolationcount", 5),
                         ("xefg.interpolationcount", 3)):
        value = _ini_int(settings.get(key))
        if value is not None and 1 <= value <= maximum:
            return value + 1, key
    return None, None


def detect_presentation_backend() -> str:
    if os.environ.get("GAMESCOPE_WAYLAND_DISPLAY"):
        return "gamescope"
    wayland = bool(os.environ.get("WAYLAND_DISPLAY"))
    display = bool(os.environ.get("DISPLAY"))
    if wayland and display:
        return "xwayland"
    if wayland:
        return "wayland"
    if display:
        return "x11"
    return "unknown"


def _sanitized_toggle(raw: str | None) -> str | None:
    if raw is None:
        return None
    if raw in ("0", "1"):
        return raw
    return "definida"


def classify_observed_backend(
    requested_backend: str,
    modules: list[str] | tuple[str, ...] = (),
    vulkan_surfaces: list[str] | tuple[str, ...] = (),
    gamescope_active: bool = False,
) -> dict:
    """Classifica o backend efetivamente observado a partir de evidência positiva."""
    mods_lower = [m.lower() for m in modules]
    surf_lower = [s.lower() for s in vulkan_surfaces]
    evidence: list[str] = []
    observed = "unknown"
    has_wayland_mod = any("winewayland.so" in m for m in mods_lower)
    has_x11_mod = any("winex11.so" in m for m in mods_lower)
    has_wayland_surf = any("vkcreatewaylandsurfacekhr" in s for s in surf_lower)
    has_x11_surf = any("vkcreatexcbsurfacekhr" in s or "vkcreatexlibsurfacekhr" in s for s in surf_lower)
    if gamescope_active:
        evidence.append("gamescope ativo confirmado")
    if has_wayland_mod:
        evidence.append("módulo winewayland.so carregado")
    if has_x11_mod:
        evidence.append("módulo winex11.so carregado")
    if has_wayland_surf:
        evidence.append("superfície vkCreateWaylandSurfaceKHR criada")
    if has_x11_surf:
        evidence.append("superfície XCB/Xlib criada")
    if has_wayland_surf and (has_wayland_mod or not has_x11_surf):
        observed = "gamescope" if gamescope_active else "wayland_native"
    elif has_x11_surf:
        observed = "gamescope" if gamescope_active else "xwayland"
    elif gamescope_active:
        observed = "gamescope"
    elif has_wayland_mod and not has_x11_mod:
        observed = "wayland_native"
    elif has_x11_mod and not has_wayland_mod:
        observed = "xwayland"
    if observed == "unknown":
        state = "unknown"
        if not evidence:
            evidence.append("sem evidência positiva de módulo ou superfície Vulkan")
    elif requested_backend != "unknown" and observed != requested_backend:
        if requested_backend == "wayland_native" and observed == "xwayland":
            state = "fallback"
        elif requested_backend == "gamescope" and observed != "gamescope":
            state = "fallback"
        else:
            state = "verified"
    else:
        state = "verified"
    return {
        "backend": observed,
        "state": state,
        "evidence": evidence,
    }


def detect_presentation_details(
    packages: dict | None = None,
    proton_versions: list[str] | None = None,
) -> dict:
    """Separa ambiente detectado, backend solicitado e backend observado (somente leitura)."""
    session_type = os.environ.get("XDG_SESSION_TYPE", "unknown") or "unknown"
    kde = "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")
    wayland_set = bool(os.environ.get("WAYLAND_DISPLAY"))
    display_set = bool(os.environ.get("DISPLAY"))
    gamescope_hint = bool(os.environ.get("GAMESCOPE_WAYLAND_DISPLAY"))
    if gamescope_hint:
        compositor = "gamescope"
    elif kde and wayland_set:
        compositor = "kwin_wayland"
    elif wayland_set:
        compositor = "wayland"
    elif display_set:
        compositor = "x11"
    else:
        compositor = "unknown"
    proton_wl = _sanitized_toggle(os.environ.get("PROTON_ENABLE_WAYLAND"))
    req_evidence: list[str] = []
    if gamescope_hint:
        requested = "gamescope"
        req_evidence.append("GAMESCOPE_WAYLAND_DISPLAY definida")
    elif proton_wl == "1" and wayland_set:
        requested = "wayland_native"
        req_evidence.append("PROTON_ENABLE_WAYLAND=1 com WAYLAND_DISPLAY definida")
    elif proton_wl == "1" and not wayland_set:
        requested = "unknown"
        req_evidence.append("PROTON_ENABLE_WAYLAND=1 sem WAYLAND_DISPLAY")
    elif wayland_set and display_set:
        requested = "xwayland"
        req_evidence.append("WAYLAND_DISPLAY e DISPLAY definidas (padrão Proton/Wine via XWayland)")
    elif wayland_set:
        requested = "wayland_native"
        req_evidence.append("somente WAYLAND_DISPLAY definida")
    elif display_set:
        requested = "x11"
        req_evidence.append("somente DISPLAY definida")
    else:
        requested = "unknown"
        req_evidence.append("nenhuma variável de servidor gráfico definida")
    if proton_wl == "0":
        req_evidence.append("PROTON_ENABLE_WAYLAND=0")
    versions: dict[str, str] = {}
    if packages:
        for pkg in ("mesa", "vulkan-radeon", "kwin", "gamescope"):
            if pkg in packages:
                versions[pkg] = packages[pkg]
    if proton_versions:
        versions["proton_detected"] = f"{len(proton_versions)} versão(ões)"
    return {
        "detected_environment": {
            "session_type": session_type,
            "kde": kde,
            "wayland_display_set": wayland_set,
            "display_set": display_set,
            "gamescope_hint": gamescope_hint,
            "compositor": compositor,
        },
        "requested_backend": {
            "backend": requested,
            "proton_enable_wayland": proton_wl,
            "evidence": req_evidence,
        },
        "observed_backend": {
            "backend": "unknown",
            "state": "unknown",
            "evidence": [
                "diagnóstico estático não inspeciona processo nem superfície Vulkan do jogo"
            ],
            "version": versions,
        },
    }


def build_presentation_policy(
    backend: str,
    candidates: list[dict],
    backend_detail: dict | None = None,
) -> dict:
    """Recomendações somente leitura; não grava INI e não aplica limites universais."""
    entries = []
    for item in candidates:
        if not item.get("has_ini"):
            continue
        multiplier = item.get("framegen_multiplier")
        overlap = (item.get("framegen_overlap") or "").strip().lower()
        present_mode = item.get("vulkan_present_mode")
        recommendations: list[str] = []
        status = "info"
        if overlap == "aftercapture" and multiplier == 2:
            status = "experimental-candidate"
            recommendations.append(
                "2× + Overlap=aftercapture: candidato experimental; ganho medido no FFXVI "
                "(Stock +7,4% base e KMS std −83%; Hybrid7 +5,5% base e KMS std −35%, com "
                "alternância residual). Validar em outras cenas; não editar o perfil original.")
        elif overlap == "aftercapture" and multiplier is not None and multiplier >= 3:
            status = "incompatible"
            recommendations.append(
                "Overlap=aftercapture não deve ser usado em 3×+: em 179 FPS piora o pacing "
                "(0,116→0,140 ms Hybrid7; 0,121→0,166 ms Stock) e em 3× automático quebra a "
                "relação 3× (saída cai para 144–168 Hz). Usar Overlap=auto/off.")
        elif multiplier == 3:
            recommendations.append(
                "3×: 179 FPS foi o melhor candidato local em 180 Hz VRR (KMS std ~0,12 ms, "
                "P99 ~6,1 ms), sem overlap; 177 é o valor histórico. Não é limite universal: "
                "validar cena/refresh e nunca combinar 179 com aftercapture.")
        elif multiplier == 2:
            recommendations.append(
                "2×: Overlap=auto/off é o padrão; Overlap=aftercapture é candidato experimental "
                "quando a GPU é o limitador (ver docs/linux/FRAME_PACING.md).")
        elif overlap == "aftercapture":
            status = "unknown"
            recommendations.append(
                "Overlap=aftercapture está definido, mas o multiplicador de FG não foi "
                "identificado no INI; tratar como configuração desconhecida, validar "
                "manualmente e não aplicar limite automático.")
        else:
            status = "unknown"
            recommendations.append(
                "Multiplicador de FG não identificado no INI; manter padrões e medir em "
                "execução. Nenhum limite automático será aplicado.")
        if present_mode and present_mode not in ("fifo", "fifo_relaxed"):
            recommendations.append(
                f"Modo de apresentação forçado ({present_mode}): validar VRR/KMS e tearing; "
                "em FFXVI os modos IMMEDIATE/MAILBOX/FIFO_RELAXED não eliminaram a alternância "
                "do Hybrid7.")
        entries.append({
            "path": item.get("path"),
            "multiplier": multiplier,
            "overlap": item.get("framegen_overlap"),
            "present_mode": present_mode,
            "status": status,
            "recommendations": recommendations,
        })
    return {
        "backend": backend,
        "presentation_backend_detail": backend_detail,
        "applied": False,
        "limits_auto_applied": False,
        "note": ("Somente diagnóstico; o instalador e a GUI não editam OptiScaler.ini nem "
                 "aplicam limites universais com base no monitor de 180 Hz."),
        "optiscaler": entries,
    }


# ---------------------------------------------------------------------------
# Manifesto do payload e segurança de caminhos
# ---------------------------------------------------------------------------

def _check_rel_path(path: object, what: str = "caminho") -> str:
    if not isinstance(path, str) or not path:
        raise DistError(f"{what} vazio ou inválido no manifesto")
    if "\x00" in path or "\\" in path:
        raise DistError(f"{what} contém caractere proibido: {path!r}")
    if path.startswith("/") or re.match(r"^[A-Za-z]:", path):
        raise DistError(f"{what} absoluto não é permitido: {path}")
    parts = path.split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise DistError(f"{what} com componente inseguro: {path}")
    if any(ord(ch) < 32 for ch in path):
        raise DistError(f"{what} com caractere de controle: {path!r}")
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts:
        raise DistError(f"{what} inseguro: {path}")
    return path


def is_managed_rel(path: str) -> bool:
    return (path.startswith(PROVIDER_PREFIX + "/")
            or path == LOADER_REL) and not path.endswith("/")


def _loads_json_bounded(path: Path, limit: int, label: str):
    if path.is_symlink():
        raise DistError(f"{label} não pode ser link simbólico: {display_path(path)}")
    if not path.is_file():
        raise DistError(f"{label} ausente: {display_path(path)}")
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise DistError(f"não foi possível ler {label}: {exc}") from exc
    if size > limit:
        raise DistError(f"{label} excede o limite de tamanho")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DistError(f"{label} inválido ou ilegível: {exc}") from exc


def validate_manifest(data: object) -> dict:
    if not isinstance(data, dict):
        raise DistError("manifesto do payload deve ser um objeto JSON")
    if data.get("schema") != MANIFEST_SCHEMA:
        raise DistError(f"schema de manifesto não suportado: {data.get('schema')!r}")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip() or len(name) > 120:
        raise DistError("manifesto sem nome válido")
    version = data.get("version")
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise DistError(f"versão inválida no manifesto: {version!r}")
    build_id = data.get("build_id")
    if not isinstance(build_id, str) or not BUILD_ID_RE.fullmatch(build_id):
        raise DistError(f"build_id inválido no manifesto: {build_id!r}")
    files = data.get("files")
    if not isinstance(files, list) or not files or len(files) > MAX_PAYLOAD_FILES:
        raise DistError("manifesto deve listar arquivos (lista não vazia e limitada)")
    seen: dict[str, dict] = {}
    roles_found: dict[str, str] = {}
    total = 0
    for index, entry in enumerate(files):
        if not isinstance(entry, dict):
            raise DistError(f"entrada {index} do manifesto não é objeto")
        rel = _check_rel_path(entry.get("path"), f"files[{index}].path")
        if rel in seen:
            raise DistError(f"caminho duplicado no manifesto: {rel}")
        if not is_managed_rel(rel):
            raise DistError(f"caminho fora das áreas gerenciadas: {rel}")
        size = entry.get("size")
        if not isinstance(size, int) or isinstance(size, bool) or size < 0 or size > MAX_PAYLOAD_FILE_BYTES:
            raise DistError(f"tamanho inválido no manifesto para {rel}")
        digest = entry.get("sha256")
        if not isinstance(digest, str) or not SHA256_RE.fullmatch(digest):
            raise DistError(f"SHA-256 inválido no manifesto para {rel}")
        role = entry.get("role")
        if not isinstance(role, str) or role not in VALID_ROLES:
            raise DistError(f"papel inválido no manifesto para {rel}: {role!r}")
        source = entry.get("source", "payload")
        if source not in VALID_SOURCES:
            raise DistError(f"origem inválida no manifesto para {rel}: {source!r}")
        category = entry.get("category", "A")
        if category not in VALID_CATEGORIES:
            raise DistError(f"categoria inválida no manifesto para {rel}: {category!r}")
        if source == "mfg_unlocker" and not rel.startswith(PROGRAMS_PREFIX):
            raise DistError(f"origem mfg_unlocker exige caminho em {PROGRAMS_PREFIX}: {rel}")
        if role in REQUIRED_ROLES:
            if REQUIRED_ROLES[role] != rel:
                raise DistError(f"papel {role} deve ser {REQUIRED_ROLES[role]}, obtido {rel}")
            if role in roles_found:
                raise DistError(f"papel {role} duplicado no manifesto")
            roles_found[role] = rel
        normalized = dict(entry)
        normalized["path"] = rel
        normalized["source"] = source
        normalized["category"] = category
        seen[rel] = normalized
        total += size
    if total > MAX_PAYLOAD_TOTAL_BYTES:
        raise DistError("payload declarado excede o limite de tamanho")
    missing = sorted(set(REQUIRED_ROLES) - set(roles_found))
    if missing:
        raise DistError("manifesto sem papéis obrigatórios: " + ", ".join(missing))
    external = data.get("external_requirements", [])
    if not isinstance(external, list):
        raise DistError("external_requirements deve ser uma lista")
    edition = data.get("edition")
    if edition is not None:
        if not isinstance(edition, dict):
            raise DistError("edition no manifesto deve ser um objeto")
        for req_key in ("id", "name", "version", "pe_build_id", "channel"):
            if not isinstance(edition.get(req_key), str) or not edition[req_key].strip():
                raise DistError(f"edition.{req_key} ausente ou inválido no manifesto")
        if not VERSION_RE.fullmatch(edition["version"]):
            raise DistError(f"edition.version inválida no manifesto: {edition['version']!r}")
        if not BUILD_ID_RE.fullmatch(edition["pe_build_id"]):
            raise DistError(f"edition.pe_build_id inválido no manifesto: {edition['pe_build_id']!r}")
        if edition["pe_build_id"] != build_id:
            raise DistError("edition.pe_build_id difere de build_id no manifesto")
    provenance = data.get("provenance")
    if provenance is not None:
        if not isinstance(provenance, dict):
            raise DistError("provenance no manifesto deve ser um objeto")
        src_commit = provenance.get("source_commit")
        if not isinstance(src_commit, str) or not re.fullmatch(r"^[0-9a-f]{40}$", src_commit):
            raise DistError("provenance.source_commit inválido no manifesto")
        if provenance.get("pe_build_id") != build_id:
            raise DistError("provenance.pe_build_id difere de build_id no manifesto")
        if not isinstance(provenance.get("runtime_frozen"), bool):
            raise DistError("provenance.runtime_frozen deve ser booleano")
        for sha_key in ("dll_sha256", "asi_sha256", "programs_manifest_sha256"):
            if sha_key in provenance and (not isinstance(provenance[sha_key], str)
                                          or not SHA256_RE.fullmatch(provenance[sha_key])):
                raise DistError(f"provenance.{sha_key} inválido no manifesto")
    result = dict(data)
    result["plugins"] = {}
    result["files"] = [seen[path] for path in sorted(seen)]
    result["_by_path"] = seen
    result["_total_bytes"] = total
    result["external_requirements"] = external
    return result


def load_payload_manifest(payload_root: Path) -> dict:
    manifest_path = payload_root / "manifest.json"
    data = _loads_json_bounded(manifest_path, MAX_MANIFEST_BYTES, "manifesto do payload")
    return validate_manifest(data)


def validate_payload_tree(payload_root: Path, manifest: dict) -> None:
    """Reject unlisted, non-regular or symlinked files in a payload directory/archive."""
    allowed = {"manifest.json"}
    allowed.update(entry["path"] for entry in manifest["files"] if entry["source"] == "payload")
    seen = set()
    for path in sorted(payload_root.rglob("*")):
        rel = path.relative_to(payload_root).as_posix()
        if path.is_symlink():
            raise DistError(f"link simbólico inesperado no payload: {rel}")
        if path.is_dir():
            continue
        if not path.is_file():
            raise DistError(f"entrada não regular no payload: {rel}")
        if rel not in allowed:
            raise DistError(f"arquivo não declarado no manifesto do payload: {rel}")
        seen.add(rel)
    if "manifest.json" not in seen:
        raise DistError("manifest.json ausente na raiz do payload")


def _assert_no_symlink_components(root: Path, rel: str) -> Path:
    current = root
    parts = rel.split("/")
    for part in parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise DistError(f"link simbólico inesperado no caminho: {display_path(current)}")
        if current.exists() and not current.is_dir():
            raise DistError(f"componente não é diretório: {display_path(current)}")
    final = current / parts[-1]
    if final.is_symlink():
        raise DistError(f"link simbólico inesperado: {display_path(final)}")
    return final


def _safe_file_from_root(root: Path, rel: str, label: str) -> Path:
    root = root.resolve()
    target = _assert_no_symlink_components(root, rel)
    if not target.is_file():
        raise DistError(f"{label} ausente: {display_path(target)}")
    try:
        resolved = target.resolve(strict=True)
    except OSError as exc:
        raise DistError(f"{label} inacessível: {exc}") from exc
    if not resolved.is_relative_to(root):
        raise DistError(f"{label} escapa do diretório permitido: {rel}")
    return target


def validate_zip_archive(archive_path: Path, dest: Path) -> None:
    if archive_path.is_symlink() or not archive_path.is_file():
        raise DistError(f"pacote compactado ausente ou inválido: {display_path(archive_path)}")
    try:
        with zipfile.ZipFile(archive_path) as archive:
            infos = archive.infolist()
            if not infos or len(infos) > MAX_ZIP_FILES:
                raise DistError("pacote compactado vazio ou com arquivos demais")
            names = set()
            total = 0
            for info in infos:
                raw = info.filename
                if "\x00" in raw or "\\" in raw:
                    raise DistError(f"nome proibido no pacote: {raw!r}")
                is_dir = raw.endswith("/")
                normalized = raw[:-1] if is_dir else raw
                if not normalized:
                    raise DistError(f"nome inválido no pacote: {raw!r}")
                rel = _check_rel_path(normalized, "caminho do pacote")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == stat.S_IFLNK:
                    raise DistError(f"link simbólico não permitido no pacote: {rel}")
                if info.flag_bits & 0x1:
                    raise DistError(f"entrada criptografada não suportada: {rel}")
                if is_dir:
                    continue
                if mode not in (0, stat.S_IFREG):
                    raise DistError(f"tipo de entrada não permitido no pacote: {rel}")
                if rel in names:
                    raise DistError(f"caminho duplicado no pacote: {rel}")
                names.add(rel)
                if info.file_size < 0 or info.file_size > MAX_PAYLOAD_FILE_BYTES:
                    raise DistError(f"arquivo grande demais no pacote: {rel}")
                total += info.file_size
                if total > MAX_ZIP_TOTAL_BYTES:
                    raise DistError("conteúdo do pacote excede o limite")
            if "manifest.json" not in names:
                raise DistError("pacote compactado não contém manifest.json na raiz")
            dest.mkdir(parents=True, exist_ok=True)
            extracted_total = 0
            for info in infos:
                raw = info.filename
                if raw.endswith("/"):
                    continue
                rel = _check_rel_path(raw, "caminho do pacote")
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                # Verify no pre-existing symlink in the fresh extraction root.
                if target.is_symlink() or target.exists():
                    raise DistError(f"colisão ao extrair o pacote: {rel}")
                written = 0
                with archive.open(info) as src, target.open("xb") as dst:
                    while True:
                        chunk = src.read(1 << 20)
                        if not chunk:
                            break
                        written += len(chunk)
                        extracted_total += len(chunk)
                        if written > MAX_PAYLOAD_FILE_BYTES:
                            raise DistError(f"arquivo grande demais ao extrair o pacote: {rel}")
                        if extracted_total > MAX_ZIP_TOTAL_BYTES:
                            raise DistError("conteúdo extraído do pacote excede o limite")
                        dst.write(chunk)
                if written != info.file_size:
                    raise DistError(f"tamanho inconsistente ao extrair o pacote: {rel}")
    except DistError:
        raise
    except (zipfile.BadZipFile, RuntimeError, OSError) as exc:
        raise DistError(f"pacote compactado inválido: {exc}") from exc


# ---------------------------------------------------------------------------
# PE / runtime externo / estado de ambiente
# ---------------------------------------------------------------------------

def inspect_pe32plus(path: Path, label: str) -> tuple[int, int]:
    if path.is_symlink() or not path.is_file():
        raise DistError(f"{label} ausente ou inválido: {display_path(path)}")
    try:
        with path.open("rb") as stream:
            head = stream.read(0x10000)
    except OSError as exc:
        raise DistError(f"não foi possível ler {label}: {exc}") from exc
    if len(head) < 0x40 or head[:2] != b"MZ":
        raise DistError(f"{label} não é um PE válido (assinatura MZ ausente)")
    lfanew = struct.unpack_from("<I", head, 0x3C)[0]
    if lfanew < 0x40 or lfanew + 24 + 2 > len(head) or head[lfanew:lfanew + 4] != b"PE\0\0":
        raise DistError(f"{label} não é um PE válido")
    machine = struct.unpack_from("<H", head, lfanew + 4)[0]
    optional_size = struct.unpack_from("<H", head, lfanew + 20)[0]
    optional = lfanew + 24
    if machine != 0x8664:
        raise DistError(f"{label} não é PE x86-64 (machine 0x{machine:04x})")
    if optional_size < 60 or optional + optional_size > len(head):
        raise DistError(f"{label} com cabeçalho opcional inválido")
    if struct.unpack_from("<H", head, optional)[0] != 0x20B:
        raise DistError(f"{label} não é PE32+ (x64)")
    return (struct.unpack_from("<I", head, lfanew + 8)[0],
            struct.unpack_from("<I", head, optional + 56)[0])


def read_xess_version(path: Path) -> str | None:
    """Find a compatible XeFG version string near the end of libxess_fg.dll."""
    try:
        size = path.stat().st_size
        with path.open("rb") as stream:
            stream.seek(max(0, size - (4 << 20)))
            data = stream.read()
    except OSError as exc:
        raise DistError(f"não foi possível ler o runtime XeSS: {exc}") from exc
    pattern = re.compile(r"(?<![0-9])1\.3\.(?:1|4)(?:\.[0-9]+)*(?![0-9])")
    for offset in (0, 1):
        text = data[offset:].decode("utf-16le", "ignore")
        match = pattern.search(text)
        if match:
            return match.group(0)
    return None


def validate_libxess(path: Path) -> str:
    identity = inspect_pe32plus(path, "libxess_fg.dll")
    version = read_xess_version(path)
    if version is None or XESS_BUILDS.get(version) != identity:
        found = version or "desconhecida"
        raise DistError(
            "libxess_fg.dll incompatível: versão "
            f"{found} (verifique TimeDateStamp e SizeOfImage para XeFG {', '.join(XESS_BUILDS)}). "
            "Use uma cópia oficial do OptiScaler/jogo ou consulte docs/rdna2/COMPATIBILITY.md.")
    return version


def find_libxess(optiscaler_root: Path) -> tuple[Path, str]:
    for candidate in (optiscaler_root / "libxess_fg.dll",
                      optiscaler_root / "OptiScaler" / "libxess_fg.dll"):
        if candidate.is_symlink():
            raise DistError(f"link simbólico inesperado para libxess_fg.dll: {display_path(candidate)}")
        if candidate.is_file():
            version = validate_libxess(candidate)
            return candidate, version
    raise DistError(
        "libxess_fg.dll não encontrado na raiz do OptiScaler nem em OptiScaler/. "
        "Copie uma versão oficial compatível (XeFG 1.3.1.78 ou 1.3.4.95) antes de instalar; "
        "o instalador não baixa nem redistribui esse runtime.")


def _safe_child_dir(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink()


def _safe_child_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def _inspect_libxess_in_dir(target: Path) -> dict:
    """Read-only inspection of libxess_fg.dll inside target (or target/OptiScaler)."""
    checked = [target / "libxess_fg.dll"]
    if target.name.lower() != "optiscaler":
        sub = target / "OptiScaler"
        if sub.is_dir() and not sub.is_symlink():
            checked.append(sub / "libxess_fg.dll")
    for candidate in checked:
        if candidate.is_symlink():
            return {
                "status": "symlink",
                "version": None,
                "path": sanitize_text(str(candidate)),
                "path_raw": str(candidate),
                "error": f"link simbólico inesperado em {display_path(candidate)}",
            }
        if candidate.is_file():
            try:
                version = validate_libxess(candidate)
                return {
                    "status": "ok",
                    "version": version,
                    "path": sanitize_text(str(candidate)),
                    "path_raw": str(candidate),
                    "error": None,
                }
            except DistError as exc:
                msg = str(exc)
                status = "unreadable" if "não foi possível ler" in msg else "incompatible"
                return {
                    "status": status,
                    "version": read_xess_version(candidate) if status == "incompatible" else None,
                    "path": sanitize_text(str(candidate)),
                    "path_raw": str(candidate),
                    "error": msg,
                }
    return {
        "status": "missing",
        "version": None,
        "path": None,
        "path_raw": None,
        "error": (
            "libxess_fg.dll não encontrado na pasta do OptiScaler. "
            "Copie uma versão oficial compatível (XeFG 1.3.1.78 ou 1.3.4.95) antes de instalar; "
            "o instalador não baixa nem redistribui esse runtime."
        ),
    }


def _scan_optiscaler_ini_candidates(root: Path, max_depth: int = 2, max_dirs: int = 40) -> list[Path]:
    """Bounded read-only scan for subdirectories containing OptiScaler.ini (no symlinks)."""
    found: list[Path] = []
    stack: list[tuple[Path, int]] = [(root, 0)]
    seen: set[str] = {str(root)}
    while stack:
        current, depth = stack.pop(0)
        if depth >= max_depth:
            continue
        try:
            children = sorted(current.iterdir(), key=lambda p: p.name.casefold())
        except OSError:
            continue
        dirs_scanned = 0
        for child in children:
            if child.name.startswith("."):
                continue
            if child.is_symlink():
                continue
            if not child.is_dir():
                continue
            dirs_scanned += 1
            if dirs_scanned > max_dirs:
                break
            key = str(child)
            if key in seen:
                continue
            seen.add(key)
            ini = child / "OptiScaler.ini"
            if ini.is_symlink():
                continue
            if ini.is_file():
                found.append(child)
                continue
            if depth + 1 < max_depth:
                stack.append((child, depth + 1))
    found.sort(key=lambda p: str(p).casefold())
    return found


def _layout_base_dict(path: Path) -> dict:
    return {
        "layout": "missing",
        "game_dir": sanitize_text(str(path)),
        "game_dir_raw": str(path),
        "ini_path": None,
        "ini_path_raw": None,
        "effective_target": None,
        "effective_target_raw": None,
        "candidates": [],
        "candidates_raw": [],
        "writable": False,
        "has_optiscaler": False,
        "libxess_status": "missing",
        "libxess_version": None,
        "libxess_path": None,
        "libxess_error": None,
        "xefg_state": "none",
        "installed_version": None,
        "installed_build_id": None,
        "file_count": 0,
        "journal_pending": False,
        "blocking_reason": None,
        "action_hint": None,
        "problems": [],
    }


def _populate_target_details(info: dict, target: Path) -> dict:
    """Populate read-only runtime, writability, and XeFG state fields for a resolved target."""
    info["effective_target"] = sanitize_text(str(target))
    info["effective_target_raw"] = str(target)
    info["has_optiscaler"] = True
    # Safety check: reject symlinks at critical managed directories inside target.
    for critical in (STATE_DIR_NAME, "custom", "plugins"):
        comp = target / critical
        if comp.is_symlink():
            info["layout"] = "invalid"
            info["blocking_reason"] = f"link simbólico inesperado em {display_path(comp)}"
            info["action_hint"] = "Remova ou corrija o link simbólico antes de instalar."
            info["problems"] = [info["blocking_reason"]]
            return info
        if comp.exists() and not comp.is_dir():
            info["layout"] = "invalid"
            info["blocking_reason"] = f"caminho crítico não é diretório: {display_path(comp)}"
            info["action_hint"] = "Verifique a pasta do OptiScaler antes de continuar."
            info["problems"] = [info["blocking_reason"]]
            return info

    info["writable"] = os.access(target, os.W_OK | os.X_OK)
    lib_info = _inspect_libxess_in_dir(target)
    info["libxess_status"] = lib_info["status"]
    info["libxess_version"] = lib_info["version"]
    info["libxess_path"] = lib_info["path"]
    info["libxess_error"] = lib_info["error"]

    state = None
    load_error = None
    try:
        state = load_state(target)
    except DistError as exc:
        load_error = str(exc)

    has_journal = _journal_file(target).is_file()
    info["journal_pending"] = has_journal

    problems: list[str] = []
    if load_error:
        info["xefg_state"] = "degraded"
        problems.append(load_error)
    elif state is not None:
        info["installed_version"] = state.get("version")
        info["installed_build_id"] = state.get("build_id")
        info["file_count"] = len(state.get("files", {}))
        problems.extend(verify_current_managed(target, state))
        if has_journal:
            problems.append("journal de transação pendente")
        info["xefg_state"] = "installed" if not problems else "degraded"
    else:
        if has_journal:
            info["xefg_state"] = "degraded"
            problems.append("journal de transação pendente")
        else:
            provider = target / PROVIDER_REL
            loader = target / LOADER_REL
            manual_present = provider.exists() or provider.is_symlink() or loader.exists() or loader.is_symlink()
            if manual_present:
                info["xefg_state"] = "unmanaged_manual"
                problems.append("arquivos do XeFG encontrados sem gerenciamento (instalação manual)")
            else:
                info["xefg_state"] = "not_installed"

    info["problems"] = problems[:20]

    # Set clear blocking reason / hint in priority order.
    if info["xefg_state"] == "degraded":
        info["blocking_reason"] = problems[0] if problems else "instalação gerenciada degradada"
        info["action_hint"] = "Execute Verificar ou Rollback para diagnosticar e recuperar."
    elif info["xefg_state"] == "unmanaged_manual":
        info["blocking_reason"] = "Arquivos XeFG manuais detectados sem registro de gerenciamento."
        info["action_hint"] = "Faça backup/remova os arquivos manuais ou use modo Avançado (--adopt-existing)."
    elif not info["writable"]:
        info["blocking_reason"] = f"Sem permissão de escrita em {display_path(target)}."
        info["action_hint"] = "Corrija as permissões da pasta do jogo antes de instalar."
    elif info["libxess_status"] != "ok":
        info["blocking_reason"] = info["libxess_error"]
        info["action_hint"] = "Adicione libxess_fg.dll oficial compatível (1.3.1.78 ou 1.3.4.95) na pasta do OptiScaler."
    return info


def resolve_optiscaler_layout(path: Path) -> dict:
    """Single source of truth resolving OptiScaler layout and effective write target (read-only).

    Layouts:
      - split_subdir: <game>/OptiScaler.ini + <game>/OptiScaler/{libxess_fg.dll|custom|plugins}
                      (effective_target is <game>/OptiScaler; works whether given <game> or <game>/OptiScaler)
      - subdir:       <game>/OptiScaler/OptiScaler.ini (or single nested child with OptiScaler.ini)
      - flat:         <dir>/OptiScaler.ini with runtime/target at <dir>
      - ambiguous:    multiple plausible OptiScaler targets found (requires explicit selection)
      - missing:      no OptiScaler.ini found
      - invalid:      empty/symlinked OptiScaler.ini or unsafe symlink
    """
    info = _layout_base_dict(path)
    if path.is_symlink():
        info["layout"] = "invalid"
        info["blocking_reason"] = f"link simbólico inesperado em {display_path(path)}"
        info["action_hint"] = "Selecione diretamente a pasta real do jogo ou do OptiScaler."
        info["problems"] = [info["blocking_reason"]]
        return info
    try:
        root = path.resolve(strict=True)
    except OSError:
        info["layout"] = "missing"
        info["blocking_reason"] = f"diretório do OptiScaler não encontrado: {display_path(path)}"
        info["action_hint"] = "Escolha uma pasta existente que contenha o jogo ou o OptiScaler."
        info["problems"] = [info["blocking_reason"]]
        return info
    if not root.is_dir():
        info["layout"] = "invalid"
        info["blocking_reason"] = f"caminho não é diretório: {display_path(path)}"
        info["action_hint"] = "Selecione uma pasta, não um arquivo."
        info["problems"] = [info["blocking_reason"]]
        return info

    info["game_dir"] = sanitize_text(str(root))
    info["game_dir_raw"] = str(root)

    ini = root / "OptiScaler.ini"
    if ini.is_symlink():
        info["layout"] = "invalid"
        info["blocking_reason"] = f"link simbólico inesperado em {display_path(ini)}"
        info["action_hint"] = "Substitua o link por um OptiScaler.ini real dentro da pasta."
        info["problems"] = [info["blocking_reason"]]
        return info

    if ini.is_file():
        if ini.stat().st_size == 0:
            info["layout"] = "invalid"
            info["blocking_reason"] = f"OptiScaler.ini vazio em {display_path(root)}"
            info["action_hint"] = "Verifique a instalação do OptiScaler nesta pasta."
            info["problems"] = [info["blocking_reason"]]
            return info

        info["ini_path"] = sanitize_text(str(ini))
        info["ini_path_raw"] = str(ini)
        sub = root / "OptiScaler"
        if sub.is_symlink():
            info["layout"] = "invalid"
            info["blocking_reason"] = f"link simbólico inesperado em {display_path(sub)}"
            info["action_hint"] = "Remova o link simbólico OptiScaler/ antes de instalar."
            info["problems"] = [info["blocking_reason"]]
            return info

        root_lib = root / "libxess_fg.dll"
        if root_lib.is_symlink():
            info["layout"] = "invalid"
            info["blocking_reason"] = f"link simbólico inesperado em {display_path(root_lib)}"
            info["action_hint"] = "Substitua o link simbólico por uma cópia real de libxess_fg.dll."
            info["problems"] = [info["blocking_reason"]]
            return info

        if _safe_child_dir(sub):
            sub_ini = sub / "OptiScaler.ini"
            sub_lib = sub / "libxess_fg.dll"
            if sub_ini.is_symlink() or sub_lib.is_symlink():
                bad = sub_ini if sub_ini.is_symlink() else sub_lib
                info["layout"] = "invalid"
                info["blocking_reason"] = f"link simbólico inesperado em {display_path(bad)}"
                info["action_hint"] = "Corrija o link simbólico dentro de OptiScaler/ antes de continuar."
                info["problems"] = [info["blocking_reason"]]
                return info

            has_root_lib = root_lib.is_file()
            has_sub_ini = sub_ini.is_file()
            has_sub_lib = sub_lib.is_file()
            has_sub_layout = (
                has_sub_lib
                or (sub / "custom").is_dir()
                or (sub / "plugins").is_dir()
            )
            if (has_root_lib and has_sub_lib) or (has_root_lib and has_sub_ini):
                cands = [root, sub.resolve(strict=True)]
                info["layout"] = "ambiguous"
                info["has_optiscaler"] = True
                info["candidates"] = [sanitize_text(str(c)) for c in cands]
                info["candidates_raw"] = [str(c) for c in cands]
                info["blocking_reason"] = "Mais de uma pasta plausível do OptiScaler foi encontrada."
                info["action_hint"] = "Escolha explicitamente qual pasta do OptiScaler deseja usar."
                return info
            if not has_root_lib and has_sub_layout and not has_sub_ini:
                info["layout"] = "split_subdir"
                return _populate_target_details(info, sub.resolve(strict=True))

        info["layout"] = "flat"
        return _populate_target_details(info, root)

    # No OptiScaler.ini directly inside root: check if root itself is the split OptiScaler/ subdir.
    if root.name.lower() == "optiscaler":
        parent = root.parent
        parent_ini = parent / "OptiScaler.ini"
        if parent_ini.is_symlink():
            info["layout"] = "invalid"
            info["blocking_reason"] = f"link simbólico inesperado em {display_path(parent_ini)}"
            info["action_hint"] = "Corrija o link simbólico OptiScaler.ini na pasta do jogo."
            info["problems"] = [info["blocking_reason"]]
            return info
        if parent_ini.is_file():
            if parent_ini.stat().st_size == 0:
                info["layout"] = "invalid"
                info["blocking_reason"] = f"OptiScaler.ini vazio em {display_path(parent)}"
                info["action_hint"] = "Verifique a instalação do OptiScaler na pasta do jogo."
                info["problems"] = [info["blocking_reason"]]
                return info
            parent_lib = parent / "libxess_fg.dll"
            root_lib = root / "libxess_fg.dll"
            if parent_lib.is_symlink() or root_lib.is_symlink():
                bad = parent_lib if parent_lib.is_symlink() else root_lib
                info["layout"] = "invalid"
                info["blocking_reason"] = f"link simbólico inesperado em {display_path(bad)}"
                info["action_hint"] = "Substitua o link simbólico por uma cópia real de libxess_fg.dll."
                info["problems"] = [info["blocking_reason"]]
                return info
            if parent_lib.is_file() and root_lib.is_file():
                cands = [parent, root]
                info["layout"] = "ambiguous"
                info["has_optiscaler"] = True
                info["candidates"] = [sanitize_text(str(c)) for c in cands]
                info["candidates_raw"] = [str(c) for c in cands]
                info["blocking_reason"] = "Mais de uma pasta plausível do OptiScaler foi encontrada."
                info["action_hint"] = "Escolha explicitamente qual pasta do OptiScaler deseja usar."
                return info
            info["game_dir"] = sanitize_text(str(parent))
            info["game_dir_raw"] = str(parent)
            info["ini_path"] = sanitize_text(str(parent_ini))
            info["ini_path_raw"] = str(parent_ini)
            info["layout"] = "split_subdir"
            return _populate_target_details(info, root)

    # Check direct OptiScaler/ subdir first, then bounded nested subdirs.
    sub = root / "OptiScaler"
    if sub.is_symlink():
        info["layout"] = "invalid"
        info["blocking_reason"] = f"link simbólico inesperado em {display_path(sub)}"
        info["action_hint"] = "Remova o link simbólico OptiScaler/ antes de continuar."
        info["problems"] = [info["blocking_reason"]]
        return info
    if _safe_child_dir(sub):
        sub_ini = sub / "OptiScaler.ini"
        if sub_ini.is_symlink():
            info["layout"] = "invalid"
            info["blocking_reason"] = f"link simbólico inesperado em {display_path(sub_ini)}"
            info["action_hint"] = "Substitua o link simbólico por um OptiScaler.ini real."
            info["problems"] = [info["blocking_reason"]]
            return info
        if sub_ini.is_file():
            if sub_ini.stat().st_size == 0:
                info["layout"] = "invalid"
                info["blocking_reason"] = f"OptiScaler.ini vazio em {display_path(sub)}"
                info["action_hint"] = "Verifique a instalação do OptiScaler nesta pasta."
                info["problems"] = [info["blocking_reason"]]
                return info
            info["ini_path"] = sanitize_text(str(sub_ini))
            info["ini_path_raw"] = str(sub_ini)
            info["layout"] = "subdir"
            return _populate_target_details(info, sub.resolve(strict=True))

    nested = _scan_optiscaler_ini_candidates(root, max_depth=2, max_dirs=40)
    if len(nested) == 1:
        cand = nested[0].resolve(strict=True)
        cand_ini = cand / "OptiScaler.ini"
        if cand_ini.stat().st_size == 0:
            info["layout"] = "invalid"
            info["blocking_reason"] = f"OptiScaler.ini vazio em {display_path(cand)}"
            info["action_hint"] = "Verifique a instalação do OptiScaler nesta pasta."
            info["problems"] = [info["blocking_reason"]]
            return info
        info["ini_path"] = sanitize_text(str(cand_ini))
        info["ini_path_raw"] = str(cand_ini)
        info["layout"] = "subdir"
        return _populate_target_details(info, cand)
    if len(nested) > 1:
        cands = [p.resolve(strict=True) for p in nested]
        info["layout"] = "ambiguous"
        info["has_optiscaler"] = True
        info["candidates"] = [sanitize_text(str(c)) for c in cands]
        info["candidates_raw"] = [str(c) for c in cands]
        info["blocking_reason"] = f"{len(cands)} instalações do OptiScaler encontradas nesta pasta."
        info["action_hint"] = "Escolha explicitamente qual pasta do OptiScaler deseja usar."
        return info

    info["layout"] = "missing"
    info["blocking_reason"] = f"OptiScaler.ini não encontrado em {display_path(root)}."
    info["action_hint"] = "Instale o OptiScaler na pasta do jogo ou escolha a pasta onde ele foi extraído."
    return info


def discover_personal_kit() -> dict:
    """Read-only auto-discovery of the permanent RX 6950 XT Personal Edition kit and 668 deps."""
    data_home = _xdg("XDG_DATA_HOME", ".local/share")
    base = data_home / "xefg-rdna2-rx6950xt-personal"
    releases_dir = base / "releases"
    current = base / "current"
    result = {
        "available": False,
        "status": "missing",
        "version": None,
        "build_id": None,
        "edition_name": None,
        "payload_dir": None,
        "payload_dir_raw": None,
        "deps_dir": None,
        "deps_dir_raw": None,
        "deps_count": 0,
        "deps_expected": 0,
        "reason": "Kit pessoal não encontrado em XDG_DATA_HOME.",
    }
    if not current.exists() and not current.is_symlink():
        return result
    if not releases_dir.is_dir() or releases_dir.is_symlink():
        result["status"] = "unsafe_symlink"
        result["reason"] = "Diretório releases/ ausente ou inválido."
        return result
    try:
        releases_real = releases_dir.resolve(strict=True)
        target = current.resolve(strict=True)
    except OSError:
        result["status"] = "missing"
        result["reason"] = "Link current do kit pessoal está quebrado."
        return result
    if target == releases_real or not target.is_relative_to(releases_real) or not target.is_dir():
        result["status"] = "unsafe_symlink"
        result["reason"] = "Link current aponta para fora de releases/ (recusado por segurança)."
        return result

    payload_dir = target / "kit" / "payload"
    manifest_path = payload_dir / "manifest.json"
    if payload_dir.is_symlink() or not payload_dir.is_dir() or manifest_path.is_symlink() or not manifest_path.is_file():
        result["status"] = "invalid_manifest"
        result["reason"] = "Manifesto do kit pessoal ausente ou inválido."
        return result
    try:
        manifest = _loads_json_bounded(manifest_path, MAX_MANIFEST_BYTES, "manifesto do kit pessoal")
    except DistError as exc:
        result["status"] = "invalid_manifest"
        result["reason"] = str(exc)
        return result
    if not isinstance(manifest, dict):
        result["status"] = "invalid_manifest"
        result["reason"] = "Manifesto do kit pessoal inválido."
        return result
    version = manifest.get("version")
    build_id = manifest.get("build_id")
    files = manifest.get("files")
    schema = manifest.get("schema")
    edition = manifest.get("edition") if isinstance(manifest.get("edition"), dict) else {}
    edition_id = edition.get("id")
    valid_edition = (
        (edition_id == PERSONAL_EDITION_ID)
        or (edition_id is None and version == PERSONAL_EDITION_VERSION and build_id == PERSONAL_EDITION_PE_BUILD_ID)
    )
    if (schema != MANIFEST_SCHEMA
            or not isinstance(version, str) or not VERSION_RE.fullmatch(version)
            or not isinstance(build_id, str) or not BUILD_ID_RE.fullmatch(build_id)
            or not valid_edition
            or not isinstance(files, list) or not files):
        result["status"] = "invalid_manifest"
        result["version"] = str(version) if version else None
        result["build_id"] = str(build_id) if build_id else None
        result["reason"] = (
            f"Manifesto incompatível no kit pessoal (edição esperada: {PERSONAL_EDITION_ID})."
        )
        return result

    deps_entries = [e for e in files if isinstance(e, dict) and e.get("source") == "deps"]
    deps_dir = target / "deps" / "xefg_mfg_programs"
    result["version"] = version
    result["build_id"] = build_id
    result["edition_name"] = manifest.get("name") or PERSONAL_EDITION_NAME
    result["payload_dir"] = sanitize_text(str(payload_dir))
    result["payload_dir_raw"] = str(payload_dir)
    result["deps_dir"] = sanitize_text(str(deps_dir))
    result["deps_dir_raw"] = str(deps_dir)
    result["deps_expected"] = len(deps_entries)

    if deps_dir.is_symlink() or not deps_dir.is_dir():
        result["status"] = "missing_deps"
        result["reason"] = "Diretório de dependências externas ausente ou inválido no kit pessoal."
        return result

    ok_count = 0
    for entry in deps_entries:
        rel = entry.get("path", "")
        if not isinstance(rel, str) or not rel.startswith(PROGRAMS_PREFIX):
            continue
        short_rel = rel[len(PROGRAMS_PREFIX):]
        cand = deps_dir / short_rel
        try:
            st = os.lstat(cand)
            if not stat.S_ISREG(st.st_mode):
                continue
            if st.st_size != entry.get("size"):
                continue
            ok_count += 1
        except OSError:
            continue
    result["deps_count"] = ok_count
    if ok_count != len(deps_entries):
        result["status"] = "missing_deps"
        result["reason"] = f"Dependências incompletas no kit pessoal ({ok_count}/{len(deps_entries)})."
        return result

    result["available"] = True
    result["status"] = "ready"
    result["reason"] = None
    return result


def _load_kit_manifest_readonly(kit: dict) -> dict | None:
    if not kit.get("available") or not kit.get("payload_dir_raw"):
        return None
    manifest_path = Path(kit["payload_dir_raw"]) / "manifest.json"
    try:
        if manifest_path.is_symlink() or not manifest_path.is_file():
            return None
        return _loads_json_bounded(manifest_path, MAX_MANIFEST_BYTES, "manifesto do kit pessoal")
    except (DistError, OSError):
        return None


def inspect_target(path: Path) -> dict:
    """Build a complete read-only inspection payload for the GUI or CLI."""
    layout = resolve_optiscaler_layout(path)
    kit = discover_personal_kit()
    kit_manifest = _load_kit_manifest_readonly(kit)
    xefg_state = layout["xefg_state"]
    kit_ready = bool(kit["available"] and kit_manifest is not None)
    can_write = bool(layout["writable"])
    lib_ok = layout["libxess_status"] == "ok"
    has_target = layout["layout"] in ("flat", "subdir", "split_subdir") and bool(layout["effective_target_raw"])

    state_obj = None
    state_corrupted = False
    if has_target:
        try:
            state_obj = load_state(Path(layout["effective_target_raw"]))
        except DistError:
            state_corrupted = True

    transition = classify_transition(state_obj, kit_manifest) if (has_target and not state_corrupted) else {
        "code": "corrupted" if state_corrupted else ("no_kit" if not kit_ready else "absent"),
        "allow_install": False,
        "allow_update": False,
        "allow_repair": False,
        "reason_pt": "Estado da instalação corrompido; verifique antes de prosseguir." if state_corrupted else "",
        "reason_en": "Installation state is corrupted; inspect before continuing." if state_corrupted else "",
        "installed_version": layout["installed_version"],
        "installed_build_id": layout["installed_build_id"],
        "available_version": kit.get("version"),
        "available_build_id": kit.get("build_id"),
    }

    update_available = bool(has_target and kit_ready and xefg_state == "installed" and transition["code"] == "upgrade")
    can_install = bool(has_target and xefg_state == "not_installed" and can_write and lib_ok and kit_ready and transition["allow_install"])
    can_update = bool(has_target and xefg_state == "installed" and can_write and lib_ok and kit_ready and transition["allow_update"])
    can_verify = bool(has_target and xefg_state in ("installed", "degraded"))
    can_uninstall = bool(has_target and xefg_state == "installed")

    # Compute repair feasibility strictly via the single read-only repair planner.
    can_repair = False
    repair_note = None
    if has_target and can_write and lib_ok and kit_ready and xefg_state in ("degraded", "unmanaged_manual") and not layout["journal_pending"]:
        try:
            rplan = build_repair_plan(Path(layout["effective_target_raw"]), kit_manifest, adopt_existing=False)
            can_repair = bool(rplan["can_repair"])
            repair_note = rplan.get("rollback_note")
        except DistError as exc:
            can_repair = False
            repair_note = str(exc)

    # Only advertise rollback when installed (or journal recovery pending) and a snapshot actually exists.
    can_rollback = False
    rollback_description = None
    if has_target and (xefg_state == "installed" or layout["journal_pending"]) and state_obj is not None:
        rb = state_obj.get("rollback")
        if isinstance(rb, dict) and TXID_RE.fullmatch(str(rb.get("txid", ""))):
            snap_path = _state_root(Path(layout["effective_target_raw"])) / "backups" / rb["txid"] / "previous.json"
            if snap_path.is_file() and not snap_path.is_symlink():
                can_rollback = True
                rollback_description = rb.get("description")

    blocking_reason = layout["blocking_reason"]
    action_hint = layout["action_hint"]
    if has_target and xefg_state == "installed" and kit_ready and transition["code"] in (
        "downgrade", "same_version_different_build", "divergent_content", "unknown_version", "incompatible_edition"
    ):
        blocking_reason = transition["reason_pt"]
        action_hint = None
    elif can_repair:
        action_hint = (
            "Instalação anterior incompleta (ex.: após instalar um novo OptiScaler). "
            "Clique em \"Instalar XeFG\" para fazer um reparo transacional preservando o histórico."
        )
    elif has_target and xefg_state in ("degraded", "unmanaged_manual") and repair_note:
        blocking_reason = repair_note
    elif has_target and not blocking_reason and not kit_ready and xefg_state == "not_installed":
        blocking_reason = kit["reason"]
        action_hint = "Restaure o kit pessoal ou use a seção Avançado para informar payload/deps manualmente."

    state_fingerprint = compute_state_fingerprint(Path(layout["effective_target_raw"])) if has_target else None

    return {
        "tool": TOOL_NAME,
        "version": VERSION,
        "edition_public_version": PERSONAL_EDITION_PUBLIC_VERSION,
        "edition_tools_version": PERSONAL_EDITION_TOOLS_VERSION,
        "layout": layout["layout"],
        "has_optiscaler": layout["has_optiscaler"],
        "game_dir": layout["game_dir"],
        "game_dir_raw": layout["game_dir_raw"],
        "ini_path": layout["ini_path"],
        "ini_path_raw": layout["ini_path_raw"],
        "effective_target": layout["effective_target"],
        "effective_target_raw": layout["effective_target_raw"],
        "candidates": layout["candidates"],
        "candidates_raw": layout["candidates_raw"],
        "writable": layout["writable"],
        "xefg_state": xefg_state,
        "installed_version": layout["installed_version"],
        "installed_build_id": layout["installed_build_id"],
        "file_count": layout["file_count"],
        "journal_pending": layout["journal_pending"],
        "state_fingerprint": state_fingerprint,
        "transition": transition["code"],
        "transition_reason_pt": transition["reason_pt"],
        "transition_reason_en": transition["reason_en"],
        "available_version": transition["available_version"],
        "available_build_id": transition["available_build_id"],
        "update_available": update_available,
        "libxess_status": layout["libxess_status"],
        "libxess_version": layout["libxess_version"],
        "libxess_path": layout["libxess_path"],
        "libxess_error": layout["libxess_error"],
        "kit": kit,
        "can_install": can_install,
        "can_repair": can_repair,
        "can_update": can_update,
        "can_verify": can_verify,
        "can_rollback": can_rollback,
        "rollback_description": rollback_description,
        "can_uninstall": can_uninstall,
        "blocking_reason": blocking_reason,
        "action_hint": action_hint,
        "problems": layout["problems"],
    }


def validate_optiscaler_root(path: Path) -> Path:
    info = resolve_optiscaler_layout(path)
    if info["layout"] in ("flat", "subdir", "split_subdir") and info["effective_target_raw"]:
        return Path(info["effective_target_raw"])
    if info["layout"] == "ambiguous":
        cands = ", ".join(info["candidates"][:4])
        raise DistError(
            f"múltiplas instalações do OptiScaler encontradas ({cands}); "
            "especifique exatamente a pasta desejada com --optiscaler-dir PATH.")
    raise DistError(
        info["blocking_reason"]
        or f"OptiScaler.ini não encontrado em {display_path(path)}. "
           "Selecione a pasta do OptiScaler extraída no jogo (a que contém OptiScaler.ini).")


def detect_gpu(sysfs_root: Path | None = None) -> dict:
    root = Path(os.environ.get("XEFG_INSTALL_SYSFS_DRM", "/sys/class/drm")) if sysfs_root is None else sysfs_root
    cards = []
    if root.is_dir():
        try:
            entries = sorted(root.glob("card[0-9]*"))
        except OSError:
            entries = []
        for card in entries:
            device = card / "device"
            try:
                vendor = (device / "vendor").read_text(encoding="ascii").strip().lower()
                device_id = (device / "device").read_text(encoding="ascii").strip().lower()
            except OSError:
                continue
            vendor = vendor.removeprefix("0x")
            device_id = device_id.removeprefix("0x")
            driver = "desconhecido"
            try:
                if (device / "driver").exists():
                    driver = (device / "driver").resolve().name
            except OSError:
                pass
            cards.append({"vendor": vendor, "device": device_id, "driver": driver,
                          "reference": (vendor, device_id) == REFERENCE_GPU})
    reference = any(card["reference"] for card in cards)
    experimental = any(card["vendor"] == "1002" and card["device"] in EXPERIMENTAL_RX6000
                       for card in cards)
    note = ("AMD Radeon RX 6950 XT (1002:73a5) compatível com o perfil de referência."
            if reference else "Nenhuma GPU de referência (1002:73a5) encontrada. Stock disponível.")
    if experimental:
        note += (" RX 6000 elegível: Hybrid7 experimental é ativado automaticamente no Wine/Proton "
                 "quando a GPU ativa e os sete shaders são validados. "
                 "Use o menu/INI, XEFG_RDNA2_PROFILE=stock ou XEFG_RDNA2_DOT4=0 para forçar Stock.")
    return {"cards": cards, "reference_found": reference, "note": note}


def read_distro() -> str:
    try:
        values = {}
        for line in Path("/etc/os-release").read_text(encoding="utf-8", errors="replace").splitlines():
            if "=" in line:
                key, value = line.split("=", 1)
                values[key] = value.strip().strip('"')
        return values.get("PRETTY_NAME") or values.get("NAME") or "Linux"
    except OSError:
        return "Linux"


def _known_dirs(root: Path, names: tuple[str, ...]) -> list[Path]:
    found = []
    for name in names:
        candidate = root / name
        if candidate.is_dir():
            found.append(candidate)
    return found


def _xdg(key: str, fallback: str) -> Path:
    path = Path(os.environ.get(key, ""))
    return path if path.is_absolute() else home_dir() / fallback


def _steam_bases() -> list[Path]:
    home = home_dir()
    roots = [home / ".steam/root", home / ".steam/steam", home / ".local/share/Steam",
             _xdg("XDG_DATA_HOME", ".local/share") / "Steam",
             home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
             home / ".var/app/com.valvesoftware.Steam/.steam/steam"]
    bases = {}
    for base in roots:
        if not base.is_dir():
            continue
        bases[os.path.realpath(base)] = base
        vdf = base / "steamapps/libraryfolders.vdf"
        if vdf.is_symlink() or not vdf.is_file():
            continue
        try:
            with vdf.open(encoding="utf-8", errors="replace") as stream:
                contents = stream.read(1 << 20)
        except OSError:
            continue
        for item in re.findall(r'(?im)^\s*"path"\s+"([^"\r\n]+)"', contents)[:64]:
            library = Path(item)
            if library.is_absolute() and (library / "steamapps").is_dir():
                bases[os.path.realpath(library)] = library
    return list(bases.values())


def _arch_versions() -> dict:
    if not shutil.which("pacman"):
        return {}
    packages = ("kwin", "plasma-workspace", "mesa", "vulkan-radeon", "lib32-vulkan-radeon")
    try:
        result = subprocess.run(["pacman", "-Q", *packages], capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired):
        return {}
    return {key: value for line in result.stdout.splitlines() if len(line.split()) == 2
            for key, value in [line.split()] if key in packages}


def _graphics_overrides() -> dict:
    # Never expose free-form filters, launch options, cache paths or arbitrary environment values.
    keys = ("PROTON_ENABLE_WAYLAND", "VKD3D_CONFIG", "VKD3D_DEVICE_FILTER", "VKD3D_SHADER_CACHE_PATH",
            "DRI_PRIME", "MESA_VK_DEVICE_SELECT", "MESA_VK_WSI_PRESENT_MODE", "RADV_PERFTEST",
            "RADV_DEBUG", "DXVK_CONFIG_FILE", "DXVK_FRAME_RATE", "MANGOHUD", "ENABLE_VKBASALT",
            "XEFG_RDNA2_PROFILE", "XEFG_RDNA2_DOT4", "XEFG_RDNA2_HYBRID", "XEFG_HOST_VSYNC",
            "XEFG_HOST_SPIN_US", "XEFG_RDNA2_SELECTIVE_PSO", "XEFG_VKD3D_INTEROP", "XEFG_RDNA2_COOPMAT",
            "XEFG_VK_PACING", "XEFG_VK_GENERATED_BIAS_US")
    safe = {"0", "1", "stock", "hybrid7", "hybrid7-experimental", "fifo", "relaxed", "immediate",
            "mailbox", "100", "250", "400", "auto", "off", "force"}
    def safe_value(key: str, value: str) -> str:
        if value in safe:
            return value
        if key == "XEFG_VK_GENERATED_BIAS_US" and re.fullmatch(r"[0-9]{1,4}", value) and int(value) <= 4000:
            return value
        return "definida"
    return {key: safe_value(key, os.environ[key]) for key in keys if key in os.environ}


def _proton_versions() -> list[str]:
    bases = []
    for steam in _steam_bases():
        bases.extend([steam / "compatibilitytools.d", steam / "steamapps/common"])
    seen = set()
    result = []
    for base in bases:
        if not base.is_dir():
            continue
        try:
            children = sorted(base.iterdir(), key=lambda item: item.name.lower())
        except OSError:
            continue
        for child in children:
            if not child.is_dir() or child.name in seen:
                continue
            if base.name == "common" and not child.name.lower().startswith("proton"):
                continue
            seen.add(child.name)
            version = ""
            for filename in ("version", "version.txt"):
                candidate = child / filename
                if candidate.is_file():
                    try:
                        version = candidate.read_text(encoding="utf-8", errors="replace").strip().splitlines()[0][:80]
                    except (OSError, IndexError):
                        version = ""
                    break
            result.append(f"{child.name} {version}".strip())
    return sorted(result)


def _steam_runtimes() -> list[str]:
    names = set()
    for steam in _steam_bases():
        for base in (steam / "steamapps/common", steam / "compatibilitytools.d"):
            if not base.is_dir():
                continue
            try:
                children = sorted(base.iterdir(), key=lambda item: item.name.lower())
            except OSError:
                continue
            for child in children:
                if child.is_dir() and child.name.lower().startswith("steamlinuxruntime"):
                    names.add(child.name)
    return sorted(names)


def _proton_prefix_count() -> int:
    seen = set()
    count = 0
    for steam in _steam_bases():
        compatdata = steam / "steamapps/compatdata"
        if not compatdata.is_dir():
            continue
        try:
            children = sorted(compatdata.iterdir())
        except OSError:
            continue
        for child in children[:4096]:
            if not child.is_dir():
                continue
            key = str(child.resolve())
            if key in seen:
                continue
            if (child / "pfx").is_dir() or (child / "version").is_file():
                seen.add(key)
                count += 1
    return count


def detect_vulkan() -> dict:
    """Read-only optional Vulkan summary; returns only device/driver identifiers, no UUIDs."""
    exe = shutil.which("vulkaninfo")
    if not exe:
        return {"available": False, "devices": [], "note": "vulkaninfo ausente no PATH"}
    env = dict(os.environ)
    env["MESA_SHADER_CACHE_DISABLE"] = "true"
    try:
        result = subprocess.run([exe, "--summary"], capture_output=True, text=True,
                                timeout=6, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return {"available": False, "devices": [], "note": "vulkaninfo não respondeu"}
    if result.returncode != 0:
        return {"available": False, "devices": [], "note": "vulkaninfo indisponível"}
    devices = []
    current = None
    keys = {"deviceName", "driverName", "driverInfo", "vendorID", "deviceID"}
    for raw_line in result.stdout.splitlines():
        line = raw_line.strip()
        if line.startswith("GPU") and line.endswith(":"):
            current = {}
            continue
        if current is None or "=" not in line:
            continue
        key, value = [part.strip() for part in line.split("=", 1)]
        if key in keys:
            current[key] = sanitize_text(value)[:160]
        if len(current) >= len(keys) and all(k in current for k in ("deviceName", "driverName")):
            devices.append(current)
            current = None
        if len(devices) >= 8:
            break
    if current and ("deviceName" in current or "driverName" in current):
        devices.append(current)
    return {"available": True, "devices": devices, "note": "resumo vulkaninfo (sem UUIDs)"}


def detect_environment(optiscaler_dir: Path | None = None, game_dir: Path | None = None) -> dict:
    home = home_dir()
    gpu = detect_gpu()
    roots = []
    if optiscaler_dir is not None:
        roots.append(("explicit", optiscaler_dir))
    if game_dir is not None and (game_dir / "OptiScaler.ini").is_file():
        roots.append(("game-dir", game_dir))
    steam_bases = _steam_bases()
    search_roots = [home / "Games", home / "GOG Games"]
    search_roots.extend(base / "steamapps/common" for base in steam_bases)
    truncated = False
    visited = 0
    for base in search_roots:
        for current, dirs, files in os.walk(base, followlinks=False):
            visited += 1
            if visited > 4000:
                truncated = True
                break
            truncated |= len(dirs) > 50
            dirs[:] = [d for d in dirs if not d.startswith(".") and not (Path(current) / d).is_symlink()][:50]
            if "OptiScaler.ini" in files:
                candidate = Path(current)
                if not any(candidate == existing for _, existing in roots):
                    roots.append(("known-root", candidate))
                dirs[:] = []
    candidates = []
    for origin, root in roots:
        item = {"origin": origin, "path": sanitize_text(str(root)),
                "path_obj": root, "exists": root.is_dir()}
        ini = root / "OptiScaler.ini"
        item["has_ini"] = ini.is_file() and not ini.is_symlink()
        settings = read_optiscaler_settings(ini) if item["has_ini"] else {}
        item["framegen_overlap"] = settings.get("framegen.overlap")
        multiplier, multiplier_source = derive_fg_multiplier(settings)
        item["framegen_multiplier"] = multiplier
        item["framegen_multiplier_source"] = multiplier_source
        present_raw = settings.get("v-sync.vulkanpresentmode")
        present_num = _ini_int(present_raw)
        item["vulkan_present_mode"] = ({
            0: "immediate", 1: "mailbox", 2: "fifo", 3: "fifo_relaxed",
            1000361000: "fifo_latest_ready",
        }.get(present_num) if present_num is not None else None)
        item["framegen_ftinput"] = settings.get("framegen.ftinput")
        item["vsync_through_vulkan"] = settings.get("v-sync.vsyncthroughvulkan")
        item["upgrade_swapchain"] = settings.get("nvngxfg.upgradeswapchain")
        item["framerate_limit"] = settings.get("framerate.frameratelimit")
        lib = root / "libxess_fg.dll"
        if not lib.is_file():
            lib = root / "OptiScaler" / "libxess_fg.dll"
        item["libxess"] = sanitize_text(str(lib)) if lib.is_file() else None
        item["installed_state"] = (root / STATE_DIR_NAME / "state.json").is_file()
        candidates.append(item)
    steam_native = _known_dirs(home, (".steam/root", ".steam/steam", ".local/share/Steam"))
    data = _xdg("XDG_DATA_HOME", ".local/share")
    config = _xdg("XDG_CONFIG_HOME", ".config")
    steam_native += _known_dirs(data, ("Steam",))
    steam_flatpak = _known_dirs(home, (".var/app/com.valvesoftware.Steam/.local/share/Steam", ".var/app/com.valvesoftware.Steam/.steam/steam"))
    launchers = {
        "heroic": _known_dirs(home, (".config/heroic", ".local/share/heroic")),
        "lutris": _known_dirs(home, (".config/lutris", ".local/share/lutris")),
        "faugus": _known_dirs(home, (".config/faugus-launcher", ".local/share/faugus-launcher")),
    }
    for name, folder in (("faugus", "faugus-launcher"), ("heroic", "heroic"), ("lutris", "lutris")):
        launchers[name].extend(base / folder for base in (config, data) if (base / folder).is_dir())
    launchers["faugus"].extend(_known_dirs(home, (".var/app/io.github.Faugus.faugus-launcher",)))
    packages = _arch_versions()
    proton_versions = _proton_versions()
    backend_detail = detect_presentation_details(packages=packages, proton_versions=proton_versions)
    session = {"type": os.environ.get("XDG_SESSION_TYPE", "desconhecido"),
               "kde": "KDE" in os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":"),
               "gamescope_hint": bool(os.environ.get("GAMESCOPE_WAYLAND_DISPLAY")),
               "wayland_display_set": bool(os.environ.get("WAYLAND_DISPLAY")),
               "display_set": bool(os.environ.get("DISPLAY")),
               "presentation_backend": detect_presentation_backend(),
               "presentation_backend_detail": backend_detail}
    return {
        "search_truncated": truncated,
        "packages": packages,
        "overrides": _graphics_overrides(),
        "platform": {"system": os.uname().sysname, "machine": os.uname().machine,
                     "kernel": os.uname().release, "distro": read_distro()},
        "session": session,
        "presentation_policy": build_presentation_policy(
            session["presentation_backend"],
            [{key: value for key, value in item.items() if key != "path_obj"} for item in candidates],
            backend_detail=backend_detail),
        "gpu": gpu,
        "vulkan": detect_vulkan(),
        "steam": {"native": bool(steam_native), "flatpak": bool(steam_flatpak),
                  "proton_versions": proton_versions,
                  "runtimes": _steam_runtimes(),
                  "proton_prefix_count": _proton_prefix_count()},
        "launchers": {name: bool(paths) for name, paths in launchers.items()},
        "optiscaler_candidates": [
            {key: value for key, value in item.items() if key != "path_obj"} for item in candidates
        ],
        "optiscaler_objects": [item for item in candidates if item["exists"] and item["has_ini"]],
        "tools": {
            "python3": sys.version.split()[0],
            "git": bool(shutil.which("git")),
            "shellcheck": bool(shutil.which("shellcheck")),
            "wine": bool(shutil.which("wine")),
            "vulkaninfo": bool(shutil.which("vulkaninfo")),
            "dxc": bool(shutil.which("dxc")),
            "glslangValidator": bool(shutil.which("glslangValidator")),
        },
    }


# ---------------------------------------------------------------------------
# Resolução de fontes do payload (payload/deps/mfg_unlocker)
# ---------------------------------------------------------------------------

@dataclass
class ResolvedSources:
    manifest: dict
    files: dict[str, dict]  # rel -> manifest entry + absolute source_path
    temp_dirs: list[tempfile.TemporaryDirectory]
    payload_root: Path
    mfg_used: bool


def _find_mfg_input(deps_dir: Path | None, explicit: Path | None) -> Path | None:
    if explicit is not None:
        return explicit
    if deps_dir is not None:
        for name in ("MFGUnlocker-v1.7.3.zip", "MFGUnlocker.dll"):
            candidate = deps_dir / name
            if candidate.is_file():
                return candidate
    return None


def resolve_payload_sources(manifest: dict, payload_root: Path,
                            deps_dir: Path | None, mfg_unlocker: Path | None,
                            work_root: Path) -> ResolvedSources:
    temp_dirs: list[tempfile.TemporaryDirectory] = []
    files: dict[str, dict] = {}
    prep_root: Path | None = None
    prep_done = False
    mfg_used = False
    try:
        for entry in manifest["files"]:
            rel = entry["path"]
            source = entry["source"]
            if source == "payload":
                src = _safe_file_from_root(payload_root, rel, "arquivo do payload")
            elif source == "deps":
                if deps_dir is None:
                    raise DistError(
                        f"{rel} exige --deps-dir com dependências locais preparadas (origem: deps)")
                try:
                    src = _safe_file_from_root(deps_dir, rel, "arquivo de dependência local")
                except DistError:
                    if not rel.startswith(PROGRAMS_PREFIX):
                        raise
                    short_rel = rel[len(PROGRAMS_PREFIX):]
                    src = _safe_file_from_root(deps_dir, short_rel, "arquivo de programa externo local")
            else:  # mfg_unlocker
                if not prep_done:
                    mfg_input = _find_mfg_input(deps_dir, mfg_unlocker)
                    if mfg_input is None:
                        raise DistError(
                            "o payload contém componentes derivados do MFG-Unlocker; forneça "
                            "--deps-dir com MFGUnlocker-v1.7.3.zip/MFGUnlocker.dll ou --mfg-unlocker PATH")
                    prep_root = work_root / "mfg-unlocker-prep"
                    try:
                        _prep.prepare_from_mfg_unlocker(mfg_input, prep_root, REPO)
                    except (_prep.PrepareError, OSError, ValueError, zipfile.BadZipFile) as exc:
                        raise DistError(f"falha ao preparar dependências locais do MFG-Unlocker: {exc}") from exc
                    prep_done = True
                    mfg_used = True
                suffix = rel[len(PROGRAMS_PREFIX):]
                candidate = _assert_no_symlink_components(prep_root, suffix)
                if not candidate.is_file():
                    raise DistError(f"dependência mfg_unlocker ausente após preparação: {rel}")
                if candidate.resolve().is_relative_to(prep_root.resolve()):
                    src = candidate
                else:
                    raise DistError(f"caminho suspeito na preparação local: {rel}")
            if src.stat().st_size != entry["size"]:
                raise DistError(
                    f"tamanho divergente para {rel}: esperado {entry['size']}, obtido {src.stat().st_size}")
            if sha256_file(src) != entry["sha256"]:
                raise DistError(f"SHA-256 divergente para {rel}; arquivo corrompido ou de outra revisão")
            item = dict(entry)
            item["source_path"] = src
            files[rel] = item
        return ResolvedSources(manifest, files, temp_dirs, payload_root, mfg_used)
    except BaseException:
        for temp in temp_dirs:
            temp.cleanup()
        raise


def validate_resolved_payload(resolved: ResolvedSources) -> None:
    manifest = resolved.manifest
    files = resolved.files
    provider = files[PROVIDER_REL]
    loader = files[LOADER_REL]
    build_id_entry = files[BUILD_ID_REL]
    inspect_pe32plus(provider["source_path"], "DLL do provedor")
    inspect_pe32plus(loader["source_path"], "carregador ASI")
    try:
        build_text = build_id_entry["source_path"].read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError) as exc:
        raise DistError(f"build_id.txt ilegível: {exc}") from exc
    if build_text != manifest["build_id"]:
        raise DistError(
            f"revisão inconsistente: build_id.txt={build_text!r} difere do manifesto {manifest['build_id']!r}")
    marker = manifest["build_id"].encode("ascii") + b"\0"
    try:
        provider_data = provider["source_path"].read_bytes()
    except OSError as exc:
        raise DistError(f"não foi possível ler a DLL do provedor: {exc}") from exc
    if marker not in provider_data:
        raise DistError(
            "revisão inconsistente: a DLL não contém o identificador compilado "
            f"{manifest['build_id']} do build_id.txt")
    # Reject a second provider DLL already sitting in our folder or a mismatched ASI layout.
    if provider["role"] != "provider_dll" or loader["role"] != "loader_asi":
        raise DistError("papéis obrigatórios do manifesto inválidos")


# ---------------------------------------------------------------------------
# Estado, trava e transação
# ---------------------------------------------------------------------------

def _state_root(target: Path) -> Path:
    return target / STATE_DIR_NAME


def _state_file(target: Path) -> Path:
    return _state_root(target) / "state.json"


def _journal_file(target: Path) -> Path:
    return _state_root(target) / "journal.json"


def _validate_state(data: object, label: str = "estado da instalação") -> dict:
    if not isinstance(data, dict):
        raise DistError(f"{label} inválido")
    if data.get("schema") != STATE_SCHEMA:
        raise DistError(f"{label} com schema não suportado")
    version = data.get("version")
    if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
        raise DistError(f"{label} com versão inválida")
    build_id = data.get("build_id")
    if not isinstance(build_id, str) or not BUILD_ID_RE.fullmatch(build_id):
        raise DistError(f"{label} com build_id inválido")
    files = data.get("files")
    if not isinstance(files, dict) or not files:
        raise DistError(f"{label} sem arquivos gerenciados")
    for rel, info in files.items():
        _check_rel_path(rel, f"{label}.files")
        if not is_managed_rel(rel):
            raise DistError(f"{label} contém caminho fora da área gerenciada: {rel}")
        if not isinstance(info, dict):
            raise DistError(f"{label} com entrada inválida para {rel}")
        if not isinstance(info.get("size"), int) or info["size"] < 0:
            raise DistError(f"{label} com tamanho inválido para {rel}")
        if not isinstance(info.get("sha256"), str) or not SHA256_RE.fullmatch(info["sha256"]):
            raise DistError(f"{label} com SHA-256 inválido para {rel}")
    return data


def load_state(target: Path) -> dict | None:
    state_root = _state_root(target)
    if state_root.is_symlink():
        raise DistError(f"estado da instalação é link simbólico inesperado: {display_path(state_root)}")
    if state_root.exists() and not state_root.is_dir():
        raise DistError(f"estado da instalação não é diretório: {display_path(state_root)}")
    path = _state_file(target)
    if path.is_symlink():
        raise DistError(f"estado da instalação é link simbólico inesperado: {display_path(path)}")
    if not path.exists():
        return None
    data = _loads_json_bounded(path, MAX_MANIFEST_BYTES, "estado da instalação")
    state = _validate_state(data)
    rollback = state.get("rollback")
    if rollback is not None:
        if not isinstance(rollback, dict) or not TXID_RE.fullmatch(str(rollback.get("txid", ""))):
            raise DistError("referência de rollback inválida no estado")
    return state


def _sync_dir(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write_bytes(path: Path, data: bytes, mode: int = 0o644) -> None:
    parent = path.parent
    parent.mkdir(parents=True, exist_ok=True)
    if parent.is_symlink():
        raise DistError(f"link simbólico inesperado no destino: {display_path(parent)}")
    fd, tmp_name = tempfile.mkstemp(prefix=".xefg-tmp-", dir=str(parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def atomic_write_json(path: Path, data: object, mode: int = 0o600) -> None:
    atomic_write_bytes(path, (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"), mode)


@contextlib.contextmanager
def installation_lock(target: Path):
    # Same inode for every process, including launchers with private TMPDIRs.
    fd = os.open(target, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise DistError(
                "outra instalação do XeFG RDNA 2 está em andamento para este OptiScaler; aguarde") from exc
        yield
    finally:
        with contextlib.suppress(OSError):
            fcntl.flock(fd, fcntl.LOCK_UN)
        with contextlib.suppress(OSError):
            os.close(fd)


def _ensure_writable_dir(path: Path, label: str) -> None:
    if path.exists() and path.is_symlink():
        raise DistError(f"link simbólico inesperado em {label}: {display_path(path)}")
    if path.exists() and not path.is_dir():
        raise DistError(f"{label} não é diretório: {display_path(path)}")
    check = path
    while not check.exists():
        parent = check.parent
        if parent == check:
            break
        check = parent
    if not check.is_dir() or not os.access(check, os.W_OK | os.X_OK):
        raise DistError(f"sem permissão de escrita em {display_path(check)}; nenhuma alteração foi feita")


def check_target_permissions(target: Path, rels: list[str], state_exists: bool) -> None:
    if not os.access(target, os.W_OK | os.X_OK):
        raise DistError(f"sem permissão de escrita em {display_path(target)}; nenhuma alteração foi feita")
    dirs = {target}
    state_root = _state_root(target)
    if state_exists:
        dirs.add(state_root)
    if state_root.is_symlink():
        raise DistError(f"link simbólico inesperado em {display_path(state_root)}")
    if state_root.exists() and not state_root.is_dir():
        raise DistError(f"estado da instalação não é diretório: {display_path(state_root)}")
    for rel in rels:
        parts = rel.split("/")[:-1]
        current = target
        for part in parts:
            current = current / part
            if current.is_symlink():
                raise DistError(f"link simbólico inesperado no caminho de destino: {display_path(current)}")
            if current.exists() and not current.is_dir():
                raise DistError(f"componente de destino não é diretório: {display_path(current)}")
            dirs.add(current)
    for directory in dirs:
        if directory.exists():
            if not os.access(directory, os.W_OK | os.X_OK):
                raise DistError(f"sem permissão de escrita em {display_path(directory)}; nenhuma alteração foi feita")
        else:
            _ensure_writable_dir(directory, "diretório de destino")


def check_free_space(target: Path, needed: int) -> None:
    probe = target
    while not probe.exists() and probe.parent != probe:
        probe = probe.parent
    try:
        free = shutil.disk_usage(str(probe)).free
    except OSError as exc:
        raise DistError(f"não foi possível verificar o espaço livre: {exc}") from exc
    if free < needed + FREE_SPACE_MARGIN:
        raise DistError(
            f"espaço insuficiente em {display_path(probe)}: livre {free} bytes, "
            f"necessário {needed + FREE_SPACE_MARGIN} bytes")


def verify_current_managed(target: Path, state: dict) -> list[str]:
    problems = []
    for rel, info in sorted(state["files"].items()):
        path = target / rel
        try:
            if path.is_symlink():
                problems.append(f"link simbólico inesperado: {rel}")
                continue
            if not path.is_file():
                problems.append(f"arquivo ausente: {rel}")
                continue
            if path.stat().st_size != info["size"]:
                problems.append(f"tamanho modificado: {rel}")
                continue
            if sha256_file(path) != info["sha256"]:
                problems.append(f"SHA-256 modificado: {rel}")
        except OSError as exc:
            problems.append(f"erro ao ler {rel}: {exc}")
    return problems


_UNSET = object()


def _check_not_hardlink(path: Path, rel: str) -> None:
    try:
        st = os.lstat(path)
    except OSError:
        return
    if stat.S_ISREG(st.st_mode) and st.st_nlink > 1:
        raise DistError(
            f"link físico (hardlink, nlink={st.st_nlink}) inesperado em {rel}; "
            "operação recusada para evitar alteração fora do destino.")


def _backup_previous_files(target: Path, state_root: Path, txid: str,
                           prev_state: dict | None, next_files: dict,
                           *, present_files: dict | None = None,
                           snapshot_previous: object = _UNSET) -> tuple[Path, int, dict]:
    backups_root = state_root / "backups"
    if backups_root.is_symlink() or (backups_root.exists() and not backups_root.is_dir()):
        raise DistError(f"diretório de backups inseguro: {display_path(backups_root)}")
    backups_root.mkdir(parents=True, exist_ok=True)
    backup_dir = backups_root / txid
    files_dir = backup_dir / "files"
    if backup_dir.exists() or backup_dir.is_symlink():
        raise DistError(f"colisão no diretório de backup: {display_path(backup_dir)}")
    files_dir.mkdir(parents=True, exist_ok=False)
    total = 0
    recorded_present: dict[str, dict] = {}
    stored_previous = prev_state if snapshot_previous is _UNSET else snapshot_previous
    source_map = present_files if present_files is not None else (prev_state["files"] if prev_state else {})
    if source_map:
        atomic_write_json(backup_dir / "previous.json", stored_previous)
        for rel, info in sorted(source_map.items()):
            src = _assert_no_symlink_components(target, rel)
            if src.is_symlink() or not src.is_file():
                raise DistError(f"arquivo anterior ausente ou inválido para backup: {rel}")
            _check_not_hardlink(src, rel)
            st = src.stat()
            if sha256_file(src) != info["sha256"]:
                raise DistError(f"arquivo gerenciado modificado manualmente: {rel}")
            mode_int = stat.S_IMODE(st.st_mode)
            recorded_present[rel] = {
                "size": info["size"],
                "sha256": info["sha256"],
                "mode": f"{mode_int:04o}",
            }
            nxt = next_files.get(rel)
            if nxt and nxt["sha256"] == info["sha256"] and nxt["size"] == info["size"]:
                continue
            dest = files_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            os.chmod(dest, mode_int)
            with dest.open("rb") as saved:
                os.fsync(saved.fileno())
            _sync_dir(dest.parent)
            if sha256_file(dest) != info["sha256"]:
                raise DistError(f"falha ao copiar backup de {rel}")
            total += info["size"]
    else:
        atomic_write_json(backup_dir / "previous.json", stored_previous)
    atomic_write_json(backup_dir / "present.json", recorded_present)
    return backup_dir, total, recorded_present


def _copy_into_staging(resolved: ResolvedSources, stage_dir: Path) -> dict[str, Path]:
    staged: dict[str, Path] = {}
    for rel, entry in sorted(resolved.files.items()):
        src = entry["source_path"]
        dest = stage_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink() or dest.exists():
            raise DistError(f"colisão no diretório de preparação: {rel}")
        with src.open("rb") as reader, dest.open("xb") as writer:
            shutil.copyfileobj(reader, writer, length=1 << 20)
        if dest.stat().st_size != entry["size"] or sha256_file(dest) != entry["sha256"]:
            raise DistError(f"cópia de preparação divergente para {rel}")
        staged[rel] = dest
    return staged


def _apply_file(target: Path, rel: str, source: Path, expected_size: int, expected_sha: str,
                mode: int = 0o644) -> None:
    dest = _assert_no_symlink_components(target, rel)
    if dest.is_symlink():
        raise DistError(f"link simbólico inesperado no destino: {rel}")
    if dest.exists():
        _check_not_hardlink(dest, rel)
    parent = dest.parent
    parent.mkdir(parents=True, exist_ok=True)
    if parent.is_symlink():
        raise DistError(f"link simbólico inesperado no destino: {rel}")
    fd, tmp_name = tempfile.mkstemp(prefix=".xefg-apply-", dir=str(parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as writer, source.open("rb") as reader:
            shutil.copyfileobj(reader, writer, length=1 << 20)
            writer.flush()
            os.fsync(writer.fileno())
        os.chmod(tmp, mode)
        if tmp.stat().st_size != expected_size or sha256_file(tmp) != expected_sha:
            raise DistError(f"arquivo preparado divergente para {rel}")
        os.replace(tmp, dest)
        _sync_dir(parent)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def _cleanup_empty_dirs(target: Path, rels: list[str]) -> None:
    dirs = set()
    for rel in rels:
        parent = (target / rel).parent
        while parent != target and parent.is_relative_to(target):
            dirs.add(parent)
            parent = parent.parent
    for directory in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        with contextlib.suppress(OSError):
            directory.rmdir()


def _remove_state_dir_if_empty(target: Path) -> None:
    root = _state_root(target)
    if root.is_dir():
        with contextlib.suppress(OSError):
            root.rmdir()


def _parse_mode(value: object, default: int = 0o644) -> int:
    if isinstance(value, int) and 0 <= value <= 0o777:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-7]{3,4}", value):
        return int(value, 8)
    return default


def _cleanup_old_backups(state_root: Path, keep_txids: str | set[str]) -> None:
    if isinstance(keep_txids, str):
        keep = {keep_txids} if keep_txids else set()
    else:
        keep = {t for t in keep_txids if t}
    backups = state_root / "backups"
    if backups.is_symlink() or not backups.is_dir():
        return
    for child in backups.iterdir():
        if TXID_RE.fullmatch(child.name) and child.name not in keep and child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
    if not any(True for _ in backups.iterdir()):
        with contextlib.suppress(OSError):
            backups.rmdir()


def recover_interrupted(target: Path) -> bool:
    """Recover from an interrupted transaction idempotently (supports journal schema v1 and v2)."""
    journal_path = _journal_file(target)
    if journal_path.is_symlink():
        raise DistError(f"journal de instalação é link simbólico inesperado: {display_path(journal_path)}")
    if not journal_path.exists():
        return False
    data = _loads_json_bounded(journal_path, MAX_MANIFEST_BYTES, "journal de instalação")
    if not isinstance(data, dict) or data.get("schema") not in SUPPORTED_JOURNAL_SCHEMAS:
        raise DistError("journal de instalação inválido; intervenção manual necessária")
    txid = data.get("txid")
    if not isinstance(txid, str) or not TXID_RE.fullmatch(txid):
        raise DistError("journal de instalação com transação inválida")
    stage = data.get("stage", "applying")
    if stage not in ("applying", "committed"):
        raise DistError(f"journal de instalação com estágio desconhecido: {stage!r}")
    state_root = _state_root(target)
    if state_root.is_symlink() or (state_root.exists() and not state_root.is_dir()):
        raise DistError(f"estado da instalação inseguro: {display_path(state_root)}")
    backup_dir = state_root / "backups" / txid
    stage_dir = state_root / f"staging-{txid}"
    for suspicious in (state_root / "backups", backup_dir, backup_dir / "files", stage_dir):
        if suspicious.is_symlink():
            raise DistError(f"link simbólico inesperado na recuperação: {display_path(suspicious)}")

    # Post-commit recovery: NEVER roll back a committed transaction — finish safe cleanup only.
    if stage == "committed":
        print("[AVISO] Finalização pendente após commit detectada; concluindo limpeza segura.")
        committed_state = data.get("committed_state")
        state_file = _state_file(target)
        keep_txids: set[str] = set()
        if committed_state is None:
            with contextlib.suppress(FileNotFoundError):
                state_file.unlink()
        else:
            committed_state = _validate_state(committed_state, "estado confirmado do journal")
            if not state_file.exists():
                atomic_write_json(state_file, committed_state)
            rb = committed_state.get("rollback")
            if isinstance(rb, dict) and TXID_RE.fullmatch(str(rb.get("txid", ""))):
                keep_txids.add(rb["txid"])
        preserved_rb = data.get("preserved_rollback_txid")
        if isinstance(preserved_rb, str) and TXID_RE.fullmatch(preserved_rb):
            keep_txids.add(preserved_rb)
        _sync_dir(state_root)
        journal_path.unlink()
        _sync_dir(state_root)
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        _cleanup_old_backups(state_root, keep_txids)
        if committed_state is None:
            next_files = data.get("files") if isinstance(data.get("files"), dict) else {}
            previous = data.get("previous") if isinstance(data.get("previous"), dict) else None
            prev_rels = list(previous.get("files", {}).keys()) if previous else []
            _cleanup_empty_dirs(target, list(set(prev_rels) - set(next_files)))
            _remove_state_dir_if_empty(target)
        print("[OK] Finalização pós-commit concluída.")
        return True

    previous = data.get("previous")
    if previous is not None:
        previous = _validate_state(previous, "estado anterior do journal")
    next_files = data.get("files")
    if not isinstance(next_files, dict):
        raise DistError("journal de instalação sem mapa de arquivos")

    # Determine which files were actually present before the interrupted transaction (preserves degraded holes).
    if data.get("schema") == 2 and isinstance(data.get("previous_present"), dict):
        expected_present = data["previous_present"]
    else:
        expected_present = previous["files"] if previous else {}

    print("[AVISO] Instalação interrompida detectada; restaurando o estado anterior de forma consistente.")
    # Validate the entire recovery plan before touching any live files.
    remove: list[Path] = []
    restore: list[tuple[str, Path, dict, int]] = []
    all_rels = sorted(set(expected_present.keys()) | set(next_files.keys())
                      | (set(previous["files"].keys()) if previous else set()))
    for rel in all_rels:
        _check_rel_path(rel, "journal.files")
        if not is_managed_rel(rel):
            raise DistError(f"journal contém caminho fora da área gerenciada: {rel}")
        dest = _assert_no_symlink_components(target, rel)
        old = expected_present.get(rel)
        if dest.exists():
            if not dest.is_file():
                raise DistError(f"destino inesperado durante recuperação: {rel}")
            _check_not_hardlink(dest, rel)
            digest = sha256_file(dest)
            if old and digest == old["sha256"]:
                # Restore original mode if needed without rewriting content.
                desired_mode = _parse_mode(old.get("mode"))
                if stat.S_IMODE(dest.stat().st_mode) != desired_mode:
                    os.chmod(dest, desired_mode)
                continue
            new = next_files.get(rel)
            if not isinstance(new, dict) or new.get("sha256") != digest:
                raise DistError(f"arquivo divergente preservado durante recuperação: {rel}")
            if not old:
                remove.append(dest)
        if old:
            backup = _assert_no_symlink_components(backup_dir, "files/" + rel)
            if not backup.is_file() or sha256_file(backup) != old["sha256"]:
                raise DistError(f"backup ausente ou corrompido para {rel}")
            restore.append((rel, backup, old, _parse_mode(old.get("mode"))))

    for rel, backup, old, mode_int in restore:
        _apply_file(target, rel, backup, old["size"], old["sha256"], mode=mode_int)
    for dest in remove:
        dest.unlink()
        _sync_dir(dest.parent)
    state_file = _state_file(target)
    if previous is not None:
        atomic_write_json(state_file, previous)
    else:
        with contextlib.suppress(FileNotFoundError):
            state_file.unlink()
    _sync_dir(state_root)
    journal_path.unlink()
    _sync_dir(state_root)
    # Remove ONLY own staging & own backup directory; preserve any earlier rollback snapshots & unknown dirs.
    for path in (stage_dir, backup_dir):
        if path.is_symlink():
            raise DistError(f"caminho de recuperação suspeito: {display_path(path)}")
        if path.exists():
            shutil.rmtree(path)
    backups_root = state_root / "backups"
    if backups_root.is_dir() and not backups_root.is_symlink():
        with contextlib.suppress(OSError):
            backups_root.rmdir()
    _cleanup_empty_dirs(target, [str(p.relative_to(target).as_posix()) for p in remove])
    if previous is None:
        _cleanup_empty_dirs(target, list(next_files))
        _remove_state_dir_if_empty(target)
    print("[OK] Recuperação da instalação interrompida concluída.")
    return True


def _write_journal(target: Path, txid: str, previous: dict | None, next_files: dict,
                   *, stage: str = "applying", operation: str = "install",
                   previous_present: dict | None = None,
                   preserved_rollback_txid: str | None = None,
                   committed_state: dict | None = None) -> None:
    state_root = _state_root(target)
    state_root.mkdir(parents=True, exist_ok=True)
    payload: dict[str, object] = {
        "schema": JOURNAL_SCHEMA,
        "stage": stage,
        "operation": operation,
        "txid": txid,
        "previous": previous,
        "previous_present": previous_present if previous_present is not None else {},
        "files": {rel: {"size": info["size"], "sha256": info["sha256"]}
                  for rel, info in next_files.items()},
        "written_at": utc_now(),
    }
    if preserved_rollback_txid:
        payload["preserved_rollback_txid"] = preserved_rollback_txid
    if stage == "committed":
        payload["committed_state"] = committed_state
    atomic_write_json(_journal_file(target), payload)


def apply_transaction(target: Path, prev_state: dict | None, resolved: ResolvedSources,
                      expected_txid: str | None = None, *, reverse: bool = False,
                      operation: str = "install",
                      present_files: dict | None = None,
                      preserved_rollback_txid: str | None = None,
                      rollback_override: object = _UNSET,
                      snapshot_previous: object = _UNSET) -> dict:
    manifest = resolved.manifest
    next_files_map = {
        entry["path"]: {
            "size": entry["size"],
            "sha256": entry["sha256"],
            "role": entry["role"],
            "category": entry["category"],
            "source": entry["source"],
            "mode": "0644",
        }
        for entry in manifest["files"]
    }
    source_present = present_files if present_files is not None else (prev_state["files"] if prev_state else {})
    # Budget staging + backup + final writes + journal margin.
    needed_space = sum(info["size"] for info in next_files_map.values()) * 2
    if source_present:
        needed_space += sum(info["size"] for rel, info in source_present.items()
                            if rel not in next_files_map
                            or next_files_map[rel]["sha256"] != info["sha256"])
    check_free_space(target, needed_space)
    txid = expected_txid or hashlib.sha256(
        f"{time.time_ns()}:{manifest['version']}:{manifest['build_id']}:{os.getpid()}".encode()).hexdigest()[:16]
    state_root = _state_root(target)
    if state_root.is_symlink():
        raise DistError(f"link simbólico inesperado em {display_path(state_root)}")
    created_state_root = not state_root.exists()
    state_root.mkdir(parents=True, exist_ok=True)
    stage_dir = state_root / f"staging-{txid}"
    backup_dir = state_root / "backups" / txid
    if (stage_dir.is_symlink() or stage_dir.exists() or backup_dir.parent.is_symlink()
            or backup_dir.is_symlink() or backup_dir.exists()):
        raise DistError("colisão ou link simbólico em diretório de transação")
    journal_written = False
    committed = False
    try:
        stage_dir.mkdir(parents=True, exist_ok=False)
        staged = _copy_into_staging(resolved, stage_dir)
        _failpoint("after_staging")
        _, _, recorded_present = _backup_previous_files(
            target, state_root, txid, prev_state, next_files_map,
            present_files=present_files, snapshot_previous=snapshot_previous,
        )
        for directory, _, _ in os.walk(backup_dir, topdown=False):
            _sync_dir(Path(directory))
        _sync_dir(backup_dir.parent)
        _sync_dir(target)
        _failpoint("after_backup")
        _write_journal(
            target, txid, prev_state, next_files_map,
            stage="applying", operation=operation,
            previous_present=recorded_present,
            preserved_rollback_txid=preserved_rollback_txid,
        )
        journal_written = True
        _sync_dir(state_root)
        _failpoint("after_journal")

        # Apply only files whose content changed (or missing files on repair / first install).
        applied_count = 0
        for rel in sorted(next_files_map):
            info = next_files_map[rel]
            old = recorded_present.get(rel)
            dest = target / rel
            if old and old["sha256"] == info["sha256"] and old["size"] == info["size"]:
                if dest.is_file() and not dest.is_symlink() and sha256_file(dest) == info["sha256"]:
                    continue
            _apply_file(target, rel, staged[rel], info["size"], info["sha256"])
            applied_count += 1
            if applied_count == 1:
                _failpoint("mid_apply")

        # Remove proven-owned files from the previous state that are no longer part of the payload.
        removed_rels: list[str] = []
        for rel in sorted(recorded_present):
            if rel in next_files_map:
                continue
            dest = _assert_no_symlink_components(target, rel)
            if dest.is_symlink():
                raise DistError(f"link simbólico inesperado ao remover arquivo antigo: {rel}")
            if dest.exists():
                if not dest.is_file():
                    raise DistError(f"arquivo antigo não regular: {rel}")
                _check_not_hardlink(dest, rel)
                dest.unlink()
                _sync_dir(dest.parent)
                removed_rels.append(rel)

        # Verify all final files before committing state.
        for rel, info in next_files_map.items():
            dest = target / rel
            if dest.is_symlink() or not dest.is_file():
                raise DistError(f"arquivo ausente após instalação: {rel}")
            if dest.stat().st_size != info["size"] or sha256_file(dest) != info["sha256"]:
                raise DistError(f"verificação pós-escrita falhou para {rel}")

        if rollback_override is not _UNSET:
            rollback_entry = rollback_override
        elif reverse:
            rollback_entry = None
        else:
            rollback_entry = {"txid": txid}

        state = {
            "schema": STATE_SCHEMA,
            "name": manifest["name"],
            "version": manifest["version"],
            "build_id": manifest["build_id"],
            "installed_at": utc_now(),
            "files": next_files_map,
            "rollback": rollback_entry,
        }
        if manifest.get("edition") is not None:
            state["edition"] = manifest["edition"]
        if manifest.get("provenance") is not None:
            state["provenance"] = manifest["provenance"]

        _failpoint("before_state_commit")
        final_state_obj = None if (reverse and not next_files_map) else state
        if final_state_obj is None:
            _state_file(target).unlink()
        else:
            atomic_write_json(_state_file(target), final_state_obj)
        # New intermediate directories must also reach disk before marking commit.
        parents = {parent for rel in next_files_map for parent in (target / rel).parents
                   if parent.is_relative_to(target)}
        for parent in sorted(parents, key=lambda item: len(item.parts), reverse=True):
            _sync_dir(parent)
        _sync_dir(state_root)
        _failpoint("after_state_commit")

        # Unambiguous durable commit point: journal switches to stage="committed".
        _write_journal(
            target, txid, prev_state, next_files_map,
            stage="committed", operation=operation,
            previous_present=recorded_present,
            preserved_rollback_txid=preserved_rollback_txid,
            committed_state=final_state_obj,
        )
        _sync_dir(state_root)
        committed = True
        _failpoint("after_journal_committed")

        # Post-commit safe cleanup.
        _journal_file(target).unlink()
        _sync_dir(state_root)
        shutil.rmtree(stage_dir, ignore_errors=True)
        keep_txids: set[str] = set()
        if isinstance(rollback_entry, dict) and rollback_entry.get("txid"):
            keep_txids.add(rollback_entry["txid"])
        if preserved_rollback_txid:
            keep_txids.add(preserved_rollback_txid)
        _cleanup_old_backups(state_root, keep_txids)
        if removed_rels:
            _cleanup_empty_dirs(target, removed_rels)
        if reverse:
            _cleanup_empty_dirs(target, list(recorded_present.keys() - next_files_map.keys()))
            _remove_state_dir_if_empty(target)
        _failpoint("post_commit_cleanup")
        return state
    except BaseException as exc:
        if committed:
            raise DistError(f"transação confirmada, verifique limpeza pendente: {exc}") from exc
        if journal_written or _journal_file(target).exists():
            try:
                recover_interrupted(target)
            except BaseException as recovery_exc:
                print(f"[ERRO] Falha na recuperação automática: {recovery_exc}", file=sys.stderr)
                print("[ERRO] O journal foi preservado; verifique o diretório antes de tentar novamente.",
                      file=sys.stderr)
        else:
            with contextlib.suppress(OSError):
                if stage_dir.exists():
                    shutil.rmtree(stage_dir)
                if backup_dir.exists():
                    shutil.rmtree(backup_dir)
            if created_state_root:
                _remove_state_dir_if_empty(target)
        if isinstance(exc, (DistError, KeyboardInterrupt, SystemExit)):
            raise
        raise DistError(f"falha durante a transação: {exc}") from exc


def _reverse_transaction(target: Path, state: dict, *, uninstall=False, dry_run=False) -> dict | None:
    """Use the same staging, backup, journal and commit protocol in both directions."""
    problems = verify_current_managed(target, state)
    if problems:
        action = "desinstalação" if uninstall else "rollback"
        raise DistError(f"arquivos gerenciados modificados ou ausentes; operação de {action} recusada: "
                        + "; ".join(problems[:5]))
    for rel in sorted(state["files"]):
        dest = _assert_no_symlink_components(target, rel)
        _check_not_hardlink(dest, rel)
    previous = None
    snapshot = None
    if not uninstall:
        rollback = state.get("rollback")
        if not isinstance(rollback, dict) or not TXID_RE.fullmatch(str(rollback.get("txid", ""))):
            raise DistError("não há snapshot de rollback disponível para esta instalação")
        snapshot = _assert_no_symlink_components(
            _state_root(target), f"backups/{rollback['txid']}/previous.json")
        if not snapshot.is_file():
            raise DistError("snapshot de rollback ausente ou corrompido")
        raw = _loads_json_bounded(snapshot, MAX_MANIFEST_BYTES, "snapshot de rollback")
        if raw is not None:
            previous = _validate_state(raw, "estado do snapshot")
    current = state["files"]
    desired = previous["files"] if previous else {}
    check_target_permissions(target, list(current.keys() | desired.keys()), state_exists=True)
    sources = {}
    for rel, info in desired.items():
        dest = _assert_no_symlink_components(target, rel)
        if not all(isinstance(info.get(key), str) for key in ("role", "category", "source")):
            raise DistError(f"metadados inválidos no snapshot de rollback: {rel}")
        if rel not in current and (dest.exists() or dest.is_symlink()):
            raise DistError(f"arquivo não gerenciado no destino de rollback: {rel}")
        if dest.exists():
            _check_not_hardlink(dest, rel)
        source = dest
        if current.get(rel, {}).get("sha256") != info["sha256"]:
            assert snapshot is not None
            source = _assert_no_symlink_components(snapshot.parent, "files/" + rel)
            if not source.is_file() or sha256_file(source) != info["sha256"]:
                raise DistError(f"backup ausente ou corrompido para rollback de {rel}")
        sources[rel] = dict(info, path=rel, source_path=source)
    manifest = dict(previous or state, files=list(sources.values()))
    if dry_run:
        check_free_space(target, sum(f["size"] for f in desired.values()) * 2 +
                         sum(f["size"] for rel, f in current.items()
                             if desired.get(rel, {}).get("sha256") != f["sha256"]))
        return previous
    resolved = ResolvedSources(manifest, sources, [], target, False)
    restored = apply_transaction(
        target, state, resolved, reverse=True,
        operation="uninstall" if uninstall else "rollback",
    )
    return restored if previous else None


def apply_rollback(target: Path, state: dict) -> dict | None:
    restored = _reverse_transaction(target, state)
    print("[OK] Rollback concluído.")
    return restored


# ---------------------------------------------------------------------------
# Operações de alto nível
# ---------------------------------------------------------------------------

def _resolve_payload(args, work_root: Path) -> tuple[dict, ResolvedSources, Path | None, dict | None]:
    """Resolve payload dir/archive/env and prepare local deps in temporary space.

    Returns (manifest, resolved, payload_root, cleanup_temp).  If the archive
    path is used, its extracted directory lives inside work_root.
    """
    payload_dir = getattr(args, "payload_dir", None)
    archive_path = getattr(args, "payload_archive", None)
    if payload_dir and archive_path:
        raise DistError("use apenas um entre --payload-dir e --payload-archive")
    if archive_path:
        payload_root = work_root / "payload-from-archive"
        validate_zip_archive(Path(archive_path), payload_root)
    elif payload_dir:
        payload_root = Path(payload_dir).resolve()
        if not payload_root.is_dir():
            raise DistError(f"diretório de payload não encontrado: {display_path(payload_dir)}")
    else:
        env_payload = os.environ.get("XEFG_PAYLOAD_DIR")
        default_payload = REPO / "dist" / "payload"
        if env_payload:
            payload_root = Path(env_payload).resolve()
            if not payload_root.is_dir():
                raise DistError(f"XEFG_PAYLOAD_DIR não é diretório: {display_path(payload_root)}")
        elif (default_payload / "manifest.json").is_file():
            payload_root = default_payload
        else:
            raise DistError(
                "payload binário não encontrado. Esta edição pública distribui código-fonte e "
                "instalador; forneça --payload-dir/--payload-archive com um pacote local autorizado "
                "ou consulte docs/rdna2/INSTALLATION.md.")
    manifest = load_payload_manifest(payload_root)
    validate_payload_tree(payload_root, manifest)
    deps_dir = Path(args.deps_dir).resolve() if getattr(args, "deps_dir", None) else None
    if deps_dir is not None and not deps_dir.is_dir():
        raise DistError(f"diretório de dependências locais não encontrado: {display_path(deps_dir)}")
    mfg = Path(args.mfg_unlocker).resolve() if getattr(args, "mfg_unlocker", None) else None
    if mfg is not None and not mfg.is_file():
        raise DistError(f"arquivo do MFG-Unlocker não encontrado: {display_path(mfg)}")
    resolved = resolve_payload_sources(manifest, payload_root, deps_dir, mfg, work_root)
    validate_resolved_payload(resolved)
    return manifest, resolved, payload_root, None


def _discover_unmanaged_state(target: Path, manifest: dict) -> dict | None:
    """Adopt only byte-identical manifest entries. Leave other paths unmanaged."""
    files = {}
    for entry in manifest["files"]:
        rel = entry["path"]
        path = _assert_no_symlink_components(target, rel)
        if not path.exists():
            continue
        if (not path.is_file() or path.stat().st_size != entry["size"]
                or sha256_file(path) != entry["sha256"]):
            raise DistError(f"adoção recusada: arquivo diferente do manifesto em {rel}")
        files[rel] = {key: entry[key] for key in ("size", "sha256", "role", "category", "source")}
        files[rel]["mode"] = "0644"
    if not files:
        return None
    build_id = manifest["build_id"]
    return {
        "schema": STATE_SCHEMA,
        "name": "XeFG RDNA 2 - Linux/Proton",
        "version": "0.0.0-adopted",
        "build_id": build_id,
        "installed_at": utc_now(),
        "files": files,
        "rollback": None,
    }


def _check_conflicts_for_new_paths(target: Path, resolved: ResolvedSources, prev_state: dict | None) -> None:
    prev_files = prev_state["files"] if prev_state else {}
    for rel in resolved.files:
        dest = _assert_no_symlink_components(target, rel)
        if dest.is_symlink():
            raise DistError(f"link simbólico inesperado no destino: {rel}")
        if dest.exists():
            _check_not_hardlink(dest, rel)
        if rel in prev_files:
            continue
        if dest.exists() or dest.is_symlink():
            raise DistError(
                f"arquivo existente não gerenciado no destino: {rel}. "
                "Nada foi sobrescrito; faça backup/remova o arquivo manualmente e tente novamente.")
    provider_dir = target / PROVIDER_PREFIX
    if provider_dir.is_symlink():
        raise DistError(f"link simbólico inesperado em {display_path(provider_dir)}")
    if provider_dir.is_dir():
        for child in provider_dir.iterdir():
            if child.is_symlink():
                raise DistError(f"link simbólico inesperado em {display_path(child)}")
            if child.is_file() and child.suffix.lower() == ".dll" and child.name != Path(PROVIDER_REL).name:
                raise DistError(
                    f"outra DLL de provedor encontrada em {PROVIDER_PREFIX}: {child.name}. "
                    "Mantenha apenas uma DLL de provedor nessa pasta antes de instalar.")
    loader_dest = target / LOADER_REL
    if loader_dest.is_symlink():
        raise DistError(f"link simbólico inesperado em {display_path(loader_dest)}")


def compute_state_fingerprint(target: Path) -> str:
    """Deterministic fingerprint of the target's XeFG installation state for TOCTOU protection."""
    state_file = _state_file(target)
    journal_file = _journal_file(target)
    state_obj = None
    if state_file.is_symlink():
        state_desc = "symlink"
    elif not state_file.exists():
        state_desc = "absent"
    else:
        try:
            state_obj = load_state(target)
            state_desc = "valid:" + sha256_bytes(json.dumps(state_obj, sort_keys=True).encode("utf-8"))
        except DistError:
            try:
                state_desc = "corrupted:" + sha256_file(state_file)
            except OSError:
                state_desc = "corrupted:unreadable"
    if journal_file.is_symlink():
        journal_desc = "symlink"
    elif journal_file.is_file():
        try:
            journal_desc = "present:" + sha256_file(journal_file)
        except OSError:
            journal_desc = "present:unreadable"
    else:
        journal_desc = "absent"

    rels = {PROVIDER_REL, LOADER_REL}
    if state_obj and isinstance(state_obj.get("files"), dict):
        rels.update(state_obj["files"].keys())
    file_summary: dict[str, str] = {}
    for rel in sorted(rels):
        p = target / rel
        try:
            if p.is_symlink():
                file_summary[rel] = "symlink"
            elif not p.exists():
                file_summary[rel] = "missing"
            elif not p.is_file():
                file_summary[rel] = "nonfile"
            else:
                st = os.lstat(p)
                file_summary[rel] = f"file:{st.st_size}:{st.st_nlink}:{sha256_file(p)}"
        except OSError:
            file_summary[rel] = "error"
    payload = {
        "state": state_desc,
        "journal": journal_desc,
        "files": file_summary,
    }
    return sha256_bytes(json.dumps(payload, sort_keys=True).encode("utf-8"))[:16]


def _verify_expected_fingerprint(target: Path, expected_fingerprint: str | None) -> None:
    if not expected_fingerprint:
        return
    actual = compute_state_fingerprint(target)
    if actual != expected_fingerprint:
        raise DistError(
            "o estado da instalação mudou após a pré-visualização "
            f"(esperado {expected_fingerprint}, atual {actual}); "
            "reinspecione o destino antes de confirmar.")


def _validate_state_root_safety(target: Path) -> None:
    state_root = _state_root(target)
    if state_root.is_symlink():
        raise DistError(f"link simbólico inesperado em {display_path(state_root)}")
    if state_root.exists() and not state_root.is_dir():
        raise DistError(f"estado da instalação não é diretório: {display_path(state_root)}")
    if state_root.exists():
        for cur, dirs, files in os.walk(state_root):
            cur_p = Path(cur)
            for name in dirs + files:
                cand = cur_p / name
                if cand.is_symlink():
                    raise DistError(f"link simbólico inesperado em {display_path(cand)}")


def _validate_preserved_rollback_snapshot(target: Path, state: dict,
                                          manifest_by_path: dict) -> tuple[str | None, str | None]:
    """Return (txid, description) if state's rollback snapshot is intact and valid for the target manifest."""
    rb = state.get("rollback")
    if not isinstance(rb, dict) or not TXID_RE.fullmatch(str(rb.get("txid", ""))):
        return None, None
    txid = rb["txid"]
    state_root = _state_root(target)
    try:
        snap_dir = _assert_no_symlink_components(state_root, f"backups/{txid}")
        snap_json = _assert_no_symlink_components(snap_dir, "previous.json")
    except DistError:
        return None, None
    if not snap_json.is_file():
        return None, None
    try:
        raw = _loads_json_bounded(snap_json, MAX_MANIFEST_BYTES, "snapshot de rollback")
    except DistError:
        return None, None
    if raw is None:
        return txid, "Remover instalação anterior (snapshot limpo)"
    try:
        prev = _validate_state(raw, "estado do snapshot")
    except DistError:
        return None, None
    for rel, info in prev["files"].items():
        tgt_entry = manifest_by_path.get(rel)
        if tgt_entry and tgt_entry["sha256"] == info["sha256"] and tgt_entry["size"] == info["size"]:
            continue
        try:
            bak_file = _assert_no_symlink_components(snap_dir, "files/" + rel)
        except DistError:
            return None, None
        if not bak_file.is_file() or sha256_file(bak_file) != info["sha256"]:
            return None, None
    return txid, f"Restaurar versão anterior ({prev['version']} / {prev['build_id']})"


def build_repair_plan(target: Path, manifest: dict, *, adopt_existing: bool = False) -> dict:
    """Single read-only transactional repair planner used by inspect, dry-run, and --install --repair.

    Guarantees:
      - Never deletes files by name without ownership proof.
      - Refuses user-modified managed files, symlinks, hardlinks, rogue provider DLLs, and downgrades.
      - Preserves any intact earlier rollback snapshot compatible with the repaired manifest.
    """
    _validate_state_root_safety(target)
    if _journal_file(target).exists():
        return {
            "can_repair": False,
            "mode": "journal_pending",
            "reason": "journal de transação pendente; execute recuperação antes de reparar",
            "prev_state": None,
            "present_files": {},
            "missing_files": [],
            "preserved_rollback_txid": None,
            "snapshot_previous": None,
            "rollback_note": None,
            "transition": None,
        }

    manifest_by_path = manifest.get("_by_path") or {
        e["path"]: e for e in manifest.get("files", []) if isinstance(e, dict) and "path" in e
    }
    state_corrupted = False
    state_error = None
    state = None
    try:
        state = load_state(target)
    except DistError as exc:
        state_corrupted = True
        state_error = str(exc)

    # Check PROVIDER_PREFIX for rogue DLLs or symlinks upfront.
    provider_dir = target / PROVIDER_PREFIX
    if provider_dir.is_symlink():
        raise DistError(f"link simbólico inesperado em {display_path(provider_dir)}")
    if provider_dir.is_dir():
        for child in provider_dir.iterdir():
            if child.is_symlink():
                raise DistError(f"link simbólico inesperado em {display_path(child)}")
            if child.is_file() and child.suffix.lower() == ".dll" and child.name != Path(PROVIDER_REL).name:
                return {
                    "can_repair": False,
                    "mode": "conflict",
                    "reason": (f"outra DLL de provedor encontrada em {PROVIDER_PREFIX}: {child.name}. "
                               "Remova-a manualmente antes de reparar."),
                    "prev_state": state,
                    "present_files": {},
                    "missing_files": [],
                    "preserved_rollback_txid": None,
                    "snapshot_previous": None,
                    "rollback_note": None,
                    "transition": None,
                }
    if (target / LOADER_REL).is_symlink():
        raise DistError(f"link simbólico inesperado em {LOADER_REL}")

    # Case 1: Corrupted state.json OR absent state.json (no ownership proof).
    if state_corrupted or state is None:
        check_rels = sorted(set(manifest_by_path) | {PROVIDER_REL, LOADER_REL})
        existing: list[str] = []
        for rel in check_rels:
            dest = _assert_no_symlink_components(target, rel)
            if dest.is_symlink():
                raise DistError(f"link simbólico inesperado durante reparo: {rel}")
            if dest.exists():
                if not dest.is_file():
                    raise DistError(f"caminho gerenciado inesperado (não é arquivo): {rel}")
                _check_not_hardlink(dest, rel)
                existing.append(rel)

        if existing:
            if not adopt_existing:
                if state_corrupted:
                    reason = (
                        f"state.json corrompido ({state_error}) com {len(existing)} arquivo(s) presentes no destino; "
                        "sem prova de propriedade, nada foi apagado. Remova manualmente ou use --adopt-existing."
                    )
                else:
                    reason = (
                        f"arquivos manuais detectados sem state.json ({', '.join(existing[:3])}); "
                        "reparo recusado para não sobrescrever arquivos não gerenciados."
                    )
                return {
                    "can_repair": False,
                    "mode": "corrupted_with_files" if state_corrupted else "unmanaged_manual",
                    "reason": reason,
                    "prev_state": None,
                    "present_files": {},
                    "missing_files": [],
                    "preserved_rollback_txid": None,
                    "snapshot_previous": None,
                    "rollback_note": None,
                    "transition": None,
                }
            # adopt_existing=True: accept ONLY if every existing file matches the manifest byte-for-byte.
            present_adopted: dict[str, dict] = {}
            for rel in existing:
                entry = manifest_by_path.get(rel)
                dest = target / rel
                if entry is None or dest.stat().st_size != entry["size"] or sha256_file(dest) != entry["sha256"]:
                    return {
                        "can_repair": False,
                        "mode": "adoption_mismatch",
                        "reason": f"adoção recusada: arquivo existente difere do manifesto em {rel}",
                        "prev_state": None,
                        "present_files": {},
                        "missing_files": [],
                        "preserved_rollback_txid": None,
                        "snapshot_previous": None,
                        "rollback_note": None,
                        "transition": None,
                    }
                present_adopted[rel] = {
                    key: entry[key] for key in ("size", "sha256", "role", "category", "source")
                }
                present_adopted[rel]["mode"] = "0644"
            return {
                "can_repair": True,
                "mode": "adopted_repair",
                "reason": None,
                "prev_state": None,
                "present_files": present_adopted,
                "missing_files": sorted(set(manifest_by_path) - set(present_adopted)),
                "preserved_rollback_txid": None,
                "snapshot_previous": None,
                "rollback_note": "Remover instalação reparada (sem versão íntegra anterior)",
                "transition": classify_transition(None, manifest),
            }

        # No managed files exist on disk -> safe to install cleanly (even if state.json was corrupted).
        tr = classify_transition(None, manifest)
        if not tr["allow_install"]:
            return {
                "can_repair": False,
                "mode": "blocked_version",
                "reason": tr["reason_pt"],
                "prev_state": None,
                "present_files": {},
                "missing_files": sorted(manifest_by_path),
                "preserved_rollback_txid": None,
                "snapshot_previous": None,
                "rollback_note": None,
                "transition": tr,
            }
        return {
            "can_repair": True,
            "mode": "corrupted_empty" if state_corrupted else "absent",
            "reason": None,
            "prev_state": None,
            "present_files": {},
            "missing_files": sorted(manifest_by_path),
            "preserved_rollback_txid": None,
            "snapshot_previous": None,
            "rollback_note": "Remover instalação reparada (sem versão íntegra anterior)",
            "transition": tr,
        }

    # Case 2: Valid state.json exists -> enforce version order & strict ownership proof!
    transition = classify_transition(state, manifest)
    if transition["code"] not in ("identical", "upgrade"):
        return {
            "can_repair": False,
            "mode": f"blocked_{transition['code']}",
            "reason": f"reparo recusado ({transition['code']}): {transition['reason_pt']}",
            "prev_state": state,
            "present_files": {},
            "missing_files": [],
            "preserved_rollback_txid": None,
            "snapshot_previous": None,
            "rollback_note": None,
            "transition": transition,
        }

    present_files: dict[str, dict] = {}
    missing_files: list[str] = []
    for rel, info in sorted(state["files"].items()):
        dest = _assert_no_symlink_components(target, rel)
        if dest.is_symlink():
            raise DistError(f"link simbólico inesperado durante reparo: {rel}")
        if not dest.exists():
            missing_files.append(rel)
            continue
        if not dest.is_file():
            raise DistError(f"caminho gerenciado inesperado durante reparo (não é arquivo): {rel}")
        _check_not_hardlink(dest, rel)
        if dest.stat().st_size != info["size"] or sha256_file(dest) != info["sha256"]:
            return {
                "can_repair": False,
                "mode": "user_modified",
                "reason": (f"arquivo gerenciado modificado manualmente: {rel}; "
                           "reparo recusado para não sobrescrever alterações locais."),
                "prev_state": state,
                "present_files": {},
                "missing_files": [],
                "preserved_rollback_txid": None,
                "snapshot_previous": None,
                "rollback_note": None,
                "transition": transition,
            }
        present_files[rel] = info

    # Reject any unmanaged file occupying a new path required by the target manifest.
    for rel in sorted(manifest_by_path):
        if rel in present_files:
            continue
        dest = _assert_no_symlink_components(target, rel)
        if dest.is_symlink():
            raise DistError(f"link simbólico inesperado no destino: {rel}")
        if dest.exists():
            _check_not_hardlink(dest, rel)
            return {
                "can_repair": False,
                "mode": "conflict",
                "reason": (f"arquivo existente não gerenciado no destino: {rel}. "
                           "Nada foi sobrescrito; remova ou faça backup manualmente antes de reparar."),
                "prev_state": state,
                "present_files": present_files,
                "missing_files": missing_files,
                "preserved_rollback_txid": None,
                "snapshot_previous": None,
                "rollback_note": None,
                "transition": transition,
            }

    # If state is completely intact and payload is identical, no repair needed.
    if not missing_files and transition["code"] == "identical":
        return {
            "can_repair": False,
            "mode": "noop_intact",
            "reason": "Instalação já está íntegra e atualizada.",
            "prev_state": state,
            "present_files": present_files,
            "missing_files": [],
            "preserved_rollback_txid": None,
            "snapshot_previous": state,
            "rollback_note": None,
            "transition": transition,
        }

    # Preserve an intact earlier rollback snapshot if compatible with the repaired manifest.
    preserved_txid, preserved_desc = _validate_preserved_rollback_snapshot(target, state, manifest_by_path)
    if preserved_txid:
        snapshot_previous = state
        rollback_note = preserved_desc
    elif not missing_files:
        # Intact previous state upgraded via repair -> snapshot the intact state for rollback.
        snapshot_previous = state
        rollback_note = f"Restaurar versão anterior ({state['version']} / {state['build_id']})"
    else:
        # Degraded state with no intact earlier snapshot -> rollback removes the repaired install cleanly.
        snapshot_previous = None
        rollback_note = "Remover instalação reparada (estado anterior incompleto)"

    return {
        "can_repair": True,
        "mode": "degraded_repair",
        "reason": None,
        "prev_state": state,
        "present_files": present_files,
        "missing_files": missing_files,
        "preserved_rollback_txid": preserved_txid,
        "snapshot_previous": snapshot_previous,
        "rollback_note": rollback_note,
        "transition": transition,
    }


def _state_matches_payload(state: dict, manifest: dict) -> bool:
    if state["version"] != manifest["version"] or state["build_id"] != manifest["build_id"]:
        return False
    if set(state["files"]) != set(manifest["_by_path"]):
        return False
    for rel, info in manifest["_by_path"].items():
        cur = state["files"][rel]
        if cur["size"] != info["size"] or cur["sha256"] != info["sha256"]:
            return False
    return True


def _make_txid(manifest: dict) -> str:
    return hashlib.sha256(
        f"{time.time_ns()}:{manifest['version']}:{manifest['build_id']}:{os.getpid()}".encode()
    ).hexdigest()[:16]


def plan_actions(target: Path, action: str, resolved: ResolvedSources | None,
                 state: dict | None) -> list[str]:
    """Return human-readable plan lines without changing anything."""
    lines = []
    if action == "install":
        if state is not None and resolved is not None:
            tr = classify_transition(state, resolved.manifest)
            if tr["code"] == "identical":
                return [f"reinstalar mesma versão {state['version']} (idempotente; nenhuma escrita)"]
            if tr["code"] in ("downgrade", "same_version_different_build",
                              "divergent_content", "unknown_version", "incompatible_edition"):
                raise DistError(f"instalação recusada ({tr['code']}): {tr['reason_pt']}")
            raise DistError("instalação existente detectada; use --update para atualizar")
        if resolved is None:
            raise DistError("payload ausente para planejar instalação")
        tr = classify_transition(None, resolved.manifest)
        if not tr["allow_install"]:
            raise DistError(f"instalação recusada ({tr['code']}): {tr['reason_pt']}")
        for rel in sorted(resolved.files):
            lines.append(f"criar {rel}")
    elif action == "update":
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada; use --install")
        if resolved is None:
            raise DistError("payload ausente para planejar atualização")
        tr = classify_transition(state, resolved.manifest)
        if tr["code"] == "identical":
            return [f"atualizar para mesma versão {state['version']} (idempotente; nenhuma escrita)"]
        if tr["code"] != "upgrade":
            raise DistError(f"atualização recusada ({tr['code']}): {tr['reason_pt']}")
        for rel, entry in sorted(resolved.files.items()):
            old = state["files"].get(rel)
            if not old:
                lines.append(f"criar {rel}")
            elif old["sha256"] != entry["sha256"] or old["size"] != entry["size"]:
                lines.append(f"atualizar {rel}")
        for rel in sorted(state["files"]):
            if rel not in resolved.files:
                lines.append(f"remover {rel}")
    elif action == "uninstall":
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada para desinstalar")
        for rel in sorted(state["files"]):
            lines.append(f"remover {rel}")
    elif action == "rollback":
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada para rollback")
        if not state.get("rollback"):
            raise DistError("não há snapshot de rollback disponível")
        previous = state["rollback"]["txid"]
        lines.append(f"restaurar snapshot {previous}")
    return lines


def do_install(target: Path, resolved: ResolvedSources, adopt_existing: bool = False,
               repair: bool = False, expected_fingerprint: str | None = None) -> int:
    with installation_lock(target):
        _validate_state_root_safety(target)
        _verify_expected_fingerprint(target, expected_fingerprint)
        if repair:
            check_target_permissions(target, list(resolved.files), state_exists=_state_root(target).exists())
            recover_interrupted(target)
            plan = build_repair_plan(target, resolved.manifest, adopt_existing=adopt_existing)
            if plan["mode"] == "noop_intact":
                cur_state = plan["prev_state"]
                assert cur_state is not None
                print(f"[OK] Instalação já está íntegra ({cur_state['version']} / {cur_state['build_id']}); "
                      "nenhum reparo necessário.")
                return 0
            if not plan["can_repair"]:
                raise DistError(plan["reason"] or "reparo recusado por segurança")
            all_rels = sorted(set(resolved.files) | set(plan["present_files"]))
            check_target_permissions(target, all_rels, state_exists=_state_root(target).exists())
            prev_proxy = {"files": plan["present_files"]} if plan["present_files"] else None
            _check_conflicts_for_new_paths(target, resolved, prev_proxy)
            txid = _make_txid(resolved.manifest)
            preserved_txid = plan["preserved_rollback_txid"]
            if preserved_txid:
                rollback_override = {
                    "txid": preserved_txid,
                    "kind": "previous_intact",
                    "description": plan["rollback_note"],
                }
                snapshot_previous = plan["prev_state"]
            elif plan["snapshot_previous"] is None:
                rollback_override = {
                    "txid": txid,
                    "kind": "clean_remove",
                    "description": plan["rollback_note"],
                }
                snapshot_previous = None
            else:
                rollback_override = {
                    "txid": txid,
                    "kind": "previous_intact",
                    "description": plan["rollback_note"],
                }
                snapshot_previous = plan["snapshot_previous"]
            state = apply_transaction(
                target,
                plan["prev_state"],
                resolved,
                expected_txid=txid,
                operation="repair",
                present_files=plan["present_files"],
                preserved_rollback_txid=preserved_txid,
                rollback_override=rollback_override,
                snapshot_previous=snapshot_previous,
            )
            print(f"[OK] Reparo transacional concluído: {state['version']} (build {state['build_id']}) "
                  f"em {display_path(target)}")
            print(f"[INFO] {len(state['files'])} arquivos gerenciados; estado em {STATE_DIR_NAME}/state.json")
            if plan["rollback_note"]:
                print(f"[INFO] Rollback disponível: {plan['rollback_note']}")
            return 0
        check_target_permissions(target, list(resolved.files), state_exists=(_state_file(target).exists()))
        recover_interrupted(target)
        state = load_state(target)
        if state is not None:
            tr = classify_transition(state, resolved.manifest)
            if tr["code"] == "identical":
                problems = verify_current_managed(target, state)
                if problems:
                    raise DistError("instalação existente com arquivos modificados: " + "; ".join(problems[:5]))
                print(f"[OK] Versão {state['version']} já instalada e íntegra em {display_path(target)}; nada a fazer.")
                return 0
            if tr["code"] in ("downgrade", "same_version_different_build",
                              "divergent_content", "unknown_version", "incompatible_edition"):
                raise DistError(f"instalação recusada ({tr['code']}): {tr['reason_pt']}")
            raise DistError("instalação existente detectada; use --update para atualizar")
        tr = classify_transition(None, resolved.manifest)
        if not tr["allow_install"]:
            raise DistError(f"instalação recusada ({tr['code']}): {tr['reason_pt']}")
        adopted = _discover_unmanaged_state(target, resolved.manifest) if adopt_existing else None
        _check_conflicts_for_new_paths(target, resolved, adopted)
        check_target_permissions(target, list(resolved.files), state_exists=False)
        txid = _make_txid(resolved.manifest)
        if adopted is not None:
            print(f"[INFO] Adotando instalação manual existente ({len(adopted['files'])} arquivos, "
                  f"build {adopted['build_id']}) com backup automático para rollback.")
            rb_override = {
                "txid": txid,
                "kind": "previous_intact",
                "description": f"Restaurar instalação adotada ({adopted['build_id']})",
            }
        else:
            rb_override = {
                "txid": txid,
                "kind": "clean_remove",
                "description": "Remover instalação anterior",
            }
        state = apply_transaction(
            target, adopted, resolved,
            expected_txid=txid,
            operation="install",
            rollback_override=rb_override,
        )
    print(f"[OK] Instalação concluída: {state['version']} (build {state['build_id']}) em {display_path(target)}")
    print(f"[INFO] {len(state['files'])} arquivos gerenciados; estado em {STATE_DIR_NAME}/state.json")
    return 0


def do_update(target: Path, resolved: ResolvedSources,
              expected_fingerprint: str | None = None) -> int:
    with installation_lock(target):
        _validate_state_root_safety(target)
        _verify_expected_fingerprint(target, expected_fingerprint)
        check_target_permissions(target, list(resolved.files), state_exists=(_state_file(target).exists()))
        recover_interrupted(target)
        state = load_state(target)
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada; use --install")
        problems = verify_current_managed(target, state)
        if problems:
            raise DistError("arquivos gerenciados modificados ou ausentes; atualização recusada: "
                            + "; ".join(problems[:5]))
        tr = classify_transition(state, resolved.manifest)
        if tr["code"] == "identical":
            print(f"[OK] Versão {state['version']} já é a versão atual; nenhuma alteração necessária.")
            return 0
        if tr["code"] != "upgrade":
            raise DistError(f"atualização recusada ({tr['code']}): {tr['reason_pt']}")
        _check_conflicts_for_new_paths(target, resolved, state)
        txid = _make_txid(resolved.manifest)
        rb_override = {
            "txid": txid,
            "kind": "previous_intact",
            "description": f"Restaurar versão anterior ({state['version']} / {state['build_id']})",
        }
        new_state = apply_transaction(
            target, state, resolved,
            expected_txid=txid,
            operation="update",
            rollback_override=rb_override,
        )
    print(f"[OK] Atualização concluída: {state['version']} -> {new_state['version']} "
          f"(build {new_state['build_id']}) em {display_path(target)}")
    return 0


def do_uninstall(target: Path, expected_fingerprint: str | None = None) -> int:
    with installation_lock(target):
        _validate_state_root_safety(target)
        _verify_expected_fingerprint(target, expected_fingerprint)
        check_target_permissions(target, [], state_exists=(_state_file(target).exists()))
        recover_interrupted(target)
        state = load_state(target)
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada para desinstalar")
        _reverse_transaction(target, state, uninstall=True)
        print(f"[OK] Desinstalação concluída: {len(state['files'])} arquivos gerenciados removidos "
              f"de {display_path(target)}; arquivos de terceiros preservados.")
        return 0


def do_rollback(target: Path, expected_fingerprint: str | None = None) -> int:
    with installation_lock(target):
        _validate_state_root_safety(target)
        _verify_expected_fingerprint(target, expected_fingerprint)
        check_target_permissions(target, [], state_exists=(_state_file(target).exists()))
        recover_interrupted(target)
        state = load_state(target)
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada para rollback")
        check_target_permissions(target, list(state["files"]), state_exists=True)
        result = apply_rollback(target, state)
        if result is not None:
            print(f"[OK] {len(result['files'])} arquivos restaurados de {display_path(target)}")
        return 0


def do_verify(target: Path, quiet: bool = False) -> tuple[int, list[str], dict | None]:
    errors: list[str] = []
    state = None
    try:
        if _journal_file(target).exists():
            errors.append("instalação interrompida detectada (journal presente); "
                          "execute --install, --update ou --rollback para recuperar")
        state = load_state(target)
        if state is None:
            errors.append("nenhuma instalação gerenciada encontrada (state.json ausente)")
        else:
            errors.extend(verify_current_managed(target, state))
        try:
            _, version = find_libxess(target)
        except DistError as exc:
            errors.append(str(exc))
    except DistError as exc:
        errors.append(str(exc))
    if not quiet:
        if errors:
            print(f"[ERRO] Verificação falhou em {display_path(target)}:")
            for item in errors[:20]:
                print(f"  - {item}")
            if len(errors) > 20:
                print(f"  - ... e mais {len(errors) - 20} ocorrência(s)")
        elif state is not None:
            print(f"[OK] Instalação íntegra em {display_path(target)}: versão {state['version']}, "
                  f"build {state['build_id']}, {len(state['files'])} arquivos verificados.")
    return (0 if not errors else 1), errors, state


def build_personal_recommendation(env: dict) -> dict:
    """Comparação somente leitura com o perfil recomendado da RX 6950 XT Personal Edition.

    Nunca edita OptiScaler.ini, variáveis permanentes ou perfis; nunca força perfil em GPU desconhecida.
    """
    gpu = env.get("gpu") or {}
    session = env.get("session") or {}
    platform = env.get("platform") or {}
    vulkan = env.get("vulkan") or {}
    policy = env.get("presentation_policy") or {}
    diffs: list[dict[str, str]] = []
    ref_gpu = bool(gpu.get("reference_found"))
    if not ref_gpu:
        diffs.append({
            "field": "gpu",
            "expected": "AMD Radeon RX 6950 XT (1002:73a5)",
            "observed": "não identificada como GPU de referência (fallback Stock preservado)",
        })
    radv_found = any("radv" in str(d.get("driverName", "")).lower() or "radv" in str(d.get("driverInfo", "")).lower()
                     for d in (vulkan.get("devices") or []))
    if not radv_found:
        diffs.append({
            "field": "vulkan_driver",
            "expected": "RADV (vulkan-radeon)",
            "observed": "RADV não confirmado no ambiente do diagnóstico",
        })
    distro_low = str(platform.get("distro", "")).lower()
    if "cachyos" not in distro_low:
        diffs.append({
            "field": "distro",
            "expected": "CachyOS Linux",
            "observed": str(platform.get("distro") or "desconhecido"),
        })
    if session.get("type") != "wayland" or not session.get("wayland_display_set"):
        diffs.append({
            "field": "session",
            "expected": "KDE KWin Wayland nativo",
            "observed": f"type={session.get('type', 'unknown')}, wayland={session.get('wayland_display_set', False)}",
        })
    if not session.get("kde"):
        diffs.append({
            "field": "desktop",
            "expected": "KDE Plasma (KWin)",
            "observed": "KDE não detectado no ambiente do diagnóstico",
        })
    ini_diffs: list[dict[str, str]] = []
    for entry in (policy.get("optiscaler") or []):
        mult = entry.get("multiplier")
        overlap = (entry.get("overlap") or "").strip().lower()
        path = str(entry.get("path") or "")
        if mult != 3:
            ini_diffs.append({
                "path": path, "field": "multiplier",
                "expected": "3× (OverrideInterpolationCount=2)",
                "observed": f"{mult}×" if mult else "desconhecido",
            })
        if overlap and overlap != "auto":
            ini_diffs.append({
                "path": path, "field": "overlap",
                "expected": "auto (nunca aftercapture em 3×)",
                "observed": overlap,
            })
    return {
        "edition_id": PERSONAL_EDITION_ID,
        "edition_name": PERSONAL_EDITION_NAME,
        "edition_public_version": PERSONAL_EDITION_PUBLIC_VERSION,
        "edition_tools_version": PERSONAL_EDITION_TOOLS_VERSION,
        "edition_version": PERSONAL_EDITION_VERSION,
        "pe_build_id": PERSONAL_EDITION_PE_BUILD_ID,
        "tools_version": VERSION,
        "manifest_schema": MANIFEST_SCHEMA,
        "read_only": True,
        "applies_changes": False,
        "target_gpu": "1002:73a5 (RX 6950 XT)",
        "reference_gpu_detected": ref_gpu,
        "fallback_profile": "stock",
        "recommended_profile": "hybrid7 (0x1C238 fase 1; 0x00000238 fase 2 no 3×)",
        "recommended_display": "CachyOS KDE KWin Wayland nativo, 2560×1440@180 Hz, VRR automático",
        "recommended_ini": {
            "DLSSG.OverrideInterpolationCount": "2 (3×)",
            "Framerate.FramerateLimit": "179",
            "FrameGen.Overlap": "auto",
            "diagnostic_capture_default": "desligada",
        },
        "vrr_note": ("Configuração de VRR automático não comprova VRR ativo em jogo; "
                     "a confirmação exige telemetria DRM em execução."),
        "environment_differences": diffs,
        "optiscaler_differences": ini_diffs,
    }


def build_doctor_report(args) -> tuple[int, dict, str]:
    optiscaler_dir = Path(args.optiscaler_dir) if getattr(args, "optiscaler_dir", None) else None
    game_dir = Path(args.game_dir) if getattr(args, "game_dir", None) else None
    env = detect_environment(optiscaler_dir, game_dir)
    lines = []
    lines.append(f"{TOOL_NAME} {VERSION} — diagnóstico (somente leitura)")
    platform = env["platform"]
    lines.append(f"Sistema: {platform['distro']} ({platform['system']}/{platform['machine']})")
    if platform["system"] != "Linux" or platform["machine"] not in ("x86_64", "amd64"):
        lines.append("[AVISO] Plataforma fora do perfil Linux x86_64; compatibilidade não prometida.")
    session = env["session"]
    lines.append(f"Sessão: {session['type']}" + (" (Wayland)" if session["wayland_display_set"] else ""))
    lines.append(f"Kernel: {platform['kernel']} | KDE: {session['kde']} | indício de Gamescope: {session['gamescope_hint']}")
    if env["packages"]:
        lines.append("Pacotes do host: " + ", ".join(f"{k} {v}" for k, v in env["packages"].items()))
    lines.append("Ambiente do diagnóstico: " + (", ".join(f"{k}={v}" for k, v in env["overrides"].items()) or "sem overrides conhecidos"))
    lines.append("Backend do jogo, VRR, GPU ativa e versão de vkd3d-proton exigem confirmação em execução.")
    if env["search_truncated"]:
        lines.append("[AVISO] Busca de instalações limitada. Use --optiscaler-dir para indicar outra biblioteca.")
    cards = env["gpu"]["cards"]
    if len(cards) > 1:
        lines.append("[AVISO] Múltiplas GPUs detectadas. Confira wmma_adapter_probe no log do jogo.")
    if cards:
        desc = ", ".join(f"{c['vendor']}:{c['device']} ({c['driver']})" for c in cards)
        lines.append(f"GPU: {desc}")
    else:
        lines.append("GPU: não detectada em /sys/class/drm")
    lines.append(("GPU de referência: " if env["gpu"]["reference_found"] else "[AVISO] ") + env["gpu"]["note"])
    vulkan = env["vulkan"]
    if vulkan["available"] and vulkan["devices"]:
        vdesc = []
        for device in vulkan["devices"][:4]:
            name = device.get("deviceName", "desconhecido")
            driver = device.get("driverName", "desconhecido")
            info = device.get("driverInfo", "")
            vdesc.append(f"{name} ({driver}{'; ' + info if info else ''})")
        lines.append("Vulkan: " + " | ".join(vdesc))
    else:
        lines.append(f"Vulkan: informações indisponíveis ({vulkan['note']})")
    lines.append(f"Steam: nativa={'sim' if env['steam']['native'] else 'não'}, "
                 f"Flatpak={'sim' if env['steam']['flatpak'] else 'não'}, "
                 f"runtimes adicionais={', '.join(env['steam']['runtimes']) if env['steam']['runtimes'] else 'nenhum'}, "
                 f"prefixos Proton detectados={env['steam']['proton_prefix_count']}")
    if env["steam"]["proton_versions"]:
        lines.append("Proton: " + ", ".join(env["steam"]["proton_versions"][:8]))
    lines.append("Launchers: " + ", ".join(
        f"{name}={'sim' if found else 'não'}" for name, found in env["launchers"].items()))
    candidates = env["optiscaler_candidates"]
    if candidates:
        lines.append("OptiScaler:")
        for item in candidates:
            status = "com OptiScaler.ini" if item["has_ini"] else "sem OptiScaler.ini"
            lines.append(f"  - {item['path']} ({item['origin']}, {status})")
            if item["has_ini"]:
                details = []
                if item.get("framegen_overlap"):
                    details.append(f"Overlap={item['framegen_overlap']}")
                if item.get("framegen_multiplier"):
                    details.append(f"FG≈{item['framegen_multiplier']}×")
                if item.get("vulkan_present_mode"):
                    details.append(f"VulkanPresentMode={item['vulkan_present_mode']}")
                if details:
                    lines.append("    " + ", ".join(details))
    else:
        lines.append("OptiScaler: não encontrado nos caminhos conhecidos (nenhuma pasta com OptiScaler.ini); use --optiscaler-dir PATH")
    policy = env["presentation_policy"]
    detail = session.get("presentation_backend_detail") or {}
    det_env = detail.get("detected_environment") or {}
    req_b = detail.get("requested_backend") or {}
    obs_b = detail.get("observed_backend") or {}
    lines.append(f"Apresentação: backend={policy['backend']}; política somente leitura, "
                 "limites automáticos=não; recomendações:")
    if detail:
        lines.append(f"  Ambiente detectado: sessão={det_env.get('session_type', 'unknown')}, "
                     f"compositor={det_env.get('compositor', 'unknown')}, "
                     f"WAYLAND_DISPLAY={'sim' if det_env.get('wayland_display_set') else 'não'}, "
                     f"DISPLAY={'sim' if det_env.get('display_set') else 'não'}")
        lines.append(f"  Backend solicitado: {req_b.get('backend', 'unknown')} "
                     f"({'; '.join(req_b.get('evidence', [])) or 'sem evidência'})")
        lines.append(f"  Backend observado: {obs_b.get('backend', 'unknown')} "
                     f"(estado={obs_b.get('state', 'unknown')}; "
                     f"{'; '.join(obs_b.get('evidence', [])) or 'sem evidência'})")
    if policy["optiscaler"]:
        for entry in policy["optiscaler"]:
            mult_text = f"{entry['multiplier']}×" if entry["multiplier"] else "desconhecido"
            lines.append(f"  - {entry['path']}: status={entry['status']}, "
                         f"FG={mult_text}, "
                         f"Overlap={entry['overlap'] or 'não definido'}, "
                         f"PresentMode={entry['present_mode'] or 'auto'}")
            for recommendation in entry["recommendations"]:
                lines.append(f"    * {recommendation}")
    else:
        lines.append("  - nenhum OptiScaler.ini com chaves de FrameGen/pacing analisado")
    tools = env["tools"]
    missing = [name for name in ("git", "wine", "vulkaninfo", "dxc", "glslangValidator")
               if not tools.get(name)]
    lines.append(f"Ferramentas: Python {tools['python3']}; ausentes/opcionais: "
                 + (", ".join(missing) if missing else "nenhuma"))
    handoff = _handoff.build_handoff_report(game_dir, env["optiscaler_candidates"])
    lines.append("Handoff vkd3d (opcional/experimental, somente leitura): " + handoff["summary"])
    for note in handoff.get("notes", [])[:4]:
        lines.append("  - " + sanitize_text(note))
    payload_available = False
    rc = 0
    try:
        if getattr(args, "payload_dir", None) or getattr(args, "payload_archive", None) or os.environ.get("XEFG_PAYLOAD_DIR"):
            with tempfile.TemporaryDirectory(prefix="xefg-doctor-") as tmp:
                _resolve_payload(args, Path(tmp))
            payload_available = True
            lines.append("Payload: local válido")
    except DistError as exc:
        rc = 1
        lines.append(f"Payload: {exc}")
    if not payload_available and "Payload:" not in "\n".join(lines):
        lines.append("Payload: não incluído nesta edição de código-fonte (use --payload-dir/--payload-archive)")
    if len(cards) and not env["gpu"]["reference_found"]:
        lines.append("[INFO] Instalação não modifica OptiScaler.ini nem fixa perfis; o runtime decide pela GPU ativa.")
    personal_rec = build_personal_recommendation(env)
    lines.append(f"Edição pessoal: {personal_rec['edition_name']} {PERSONAL_EDITION_PUBLIC_VERSION} "
                 f"(ferramentas {PERSONAL_EDITION_TOOLS_VERSION} | runtime {personal_rec['edition_version']} / "
                 f"PE {personal_rec['pe_build_id']} | instalador {VERSION} | manifesto v{MANIFEST_SCHEMA})")
    lines.append(f"Recomendação (somente leitura): {personal_rec['recommended_display']}; "
                 f"{personal_rec['recommended_profile']}; 3× (OverrideInterpolationCount=2), "
                 f"FramerateLimit=179, Overlap=auto; captura/dumps desligados por padrão.")
    if personal_rec["environment_differences"]:
        lines.append("Diferenças do ambiente em relação à recomendação:")
        for d in personal_rec["environment_differences"]:
            lines.append(f"  - {d['field']}: observado={d['observed']} | esperado={d['expected']}")
    if personal_rec["optiscaler_differences"]:
        lines.append("Diferenças de INI em relação à recomendação (não editadas):")
        for d in personal_rec["optiscaler_differences"]:
            lines.append(f"  - {d['path']} [{d['field']}]: observado={d['observed']} | esperado={d['expected']}")
    lines.append("  * " + personal_rec["vrr_note"])
    text = "\n".join(lines)
    return rc, {"environment": env, "presentation_policy": env["presentation_policy"],
                "vkd3d_handoff": handoff,
                "edition": {
                    "id": PERSONAL_EDITION_ID,
                    "name": PERSONAL_EDITION_NAME,
                    "public_version": PERSONAL_EDITION_PUBLIC_VERSION,
                    "tools_version_pkg": PERSONAL_EDITION_TOOLS_VERSION,
                    "version": PERSONAL_EDITION_VERSION,
                    "pe_build_id": PERSONAL_EDITION_PE_BUILD_ID,
                    "tools_version": VERSION,
                    "manifest_schema": MANIFEST_SCHEMA,
                },
                "personal_recommendation": personal_rec,
                "payload_available": payload_available, "text": text}, text


def _write_report(path: Path, text: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_symlink() or path.exists():
            raise DistError("relatório exige um arquivo novo")
        with tempfile.TemporaryDirectory(dir=path.parent) as work:
            tmp = Path(work) / "report"
            atomic_write_bytes(tmp, (sanitize_text(text) + "\n").encode(), 0o600)
            os.link(tmp, path)
    except OSError as exc:
        raise DistError(f"não foi possível gravar o relatório em {display_path(path)}: {exc}") from exc


def _json_payload(payload: object) -> str:
    return sanitize_text(json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False))


PROFILE_CATALOG = {
    "stock": {
        "runtime": "Stock original, sempre disponível como fallback",
        "activation": "padrão fora dos elegíveis; XEFG_RDNA2_PROFILE=stock ou tools/rdna2.py stock",
    },
    "hybrid7": {
        "runtime": "Hybrid7 oficial: máscara 0x1C238, sete camadas Wave32/DP4a e dez Stock",
        "activation": "automático na RX 6950 XT elegível; explícito com XEFG_RDNA2_PROFILE=hybrid7",
    },
    "hybrid7-experimental": {
        "runtime": "Hybrid7 restrito às RX 6000 listadas sob Wine/Proton, com fallback Stock",
        "activation": "automático nas placas listadas; alias explícito hybrid7-experimental",
    },
}


def _list_profiles(as_json: bool) -> int:
    if as_json:
        print(_json_payload({"tool": TOOL_NAME, "version": VERSION, "profiles": PROFILE_CATALOG}))
        return 0
    print(f"Perfis do XeFG RDNA 2 ({VERSION}):")
    for name, item in PROFILE_CATALOG.items():
        print(f"  {name}: {item['runtime']}")
        print(f"    ativação: {item['activation']}")
    return 0


def _clean_label(value: object, limit: int = 160) -> str:
    if not isinstance(value, str):
        return ""
    return "".join(ch for ch in value if ord(ch) >= 32 and ch != "\x7f").strip()[:limit]


def _steam_games(limit: int = 512) -> list[dict]:
    """Read-only list of installed Steam games from local appmanifest files."""
    games: list[dict] = []
    seen: set[str] = set()
    for steam in _steam_bases():
        apps = steam / "steamapps"
        if apps.is_symlink() or not apps.is_dir():
            continue
        try:
            manifests = sorted(apps.glob("appmanifest_*.acf"))[:limit]
        except OSError:
            continue
        for manifest in manifests:
            if manifest.is_symlink() or not manifest.is_file():
                continue
            try:
                if manifest.stat().st_size > 256 * 1024:
                    continue
                raw = manifest.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            def field(key: str) -> str:
                match = re.search(r'(?m)^\s*"' + re.escape(key) + r'"\s+"([^"\r\n]*)"', raw)
                return match.group(1) if match else ""

            appid = field("appid")
            name = _clean_label(field("name"))
            installdir = field("installdir")
            if not appid.isdigit() or not name or not installdir:
                continue
            if installdir in (".", "..") or any(ch in installdir for ch in ("/", "\\", "\x00")):
                continue
            game_dir = apps / "common" / installdir
            try:
                if game_dir.is_symlink() or not game_dir.is_dir():
                    continue
                resolved = game_dir.resolve()
            except OSError:
                continue
            key = str(resolved)
            if key in seen:
                continue
            seen.add(key)
            games.append({"_game_dir": resolved, "name": name, "launcher": "steam", "appid": appid})
    return games


def _faugus_games(limit: int = 512) -> list[dict]:
    """Read-only list of Faugus entries whose game directory still exists."""
    home = home_dir()
    config = _xdg("XDG_CONFIG_HOME", ".config")
    data = _xdg("XDG_DATA_HOME", ".local/share")
    candidates = [
        config / "faugus-launcher/games.json",
        data / "faugus-launcher/games.json",
        home / ".config/faugus-launcher/games.json",
        home / ".local/share/faugus-launcher/games.json",
        home / ".var/app/io.github.Faugus.faugus-launcher/config/faugus-launcher/games.json",
        home / ".var/app/io.github.Faugus.faugus-launcher/data/faugus-launcher/games.json",
    ]
    seen_files: set[str] = set()
    games: list[dict] = []
    seen_games: set[tuple[str, str]] = set()
    for candidate in candidates:
        if not candidate.is_file() or candidate.is_symlink():
            continue
        try:
            key = os.path.realpath(candidate)
            if key in seen_files:
                continue
            seen_files.add(key)
            if candidate.stat().st_size > 2 * 1024 * 1024:
                continue
            payload = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        items = payload if isinstance(payload, list) else payload.get("games", []) if isinstance(payload, dict) else []
        if not isinstance(items, list):
            continue
        for item in items[:limit]:
            if not isinstance(item, dict):
                continue
            game_path = item.get("path")
            title = _clean_label(item.get("title") or item.get("gameid"))
            if not isinstance(game_path, str) or not title:
                continue
            path = Path(game_path).expanduser()
            if not path.is_absolute():
                continue
            try:
                game_dir = path if path.is_dir() else path.parent
                if not game_dir.is_dir():
                    continue
                resolved = game_dir.resolve()
            except OSError:
                continue
            gameid = _clean_label(item.get("gameid"), 80)
            dedupe = (str(resolved), title.casefold())
            if dedupe in seen_games:
                continue
            seen_games.add(dedupe)
            entry = {"_game_dir": resolved, "name": title, "launcher": "faugus"}
            if gameid:
                entry["gameid"] = gameid
            games.append(entry)
    return games


def _game_id_for(game: dict, game_dir: Path) -> str:
    digest = sha256_bytes(str(game_dir).encode("utf-8", errors="surrogateescape"))[:12]
    launcher = game["launcher"]
    ident = game.get("appid") or game.get("gameid")
    if ident:
        return f"{launcher}:{ident}:{digest}"
    return f"{launcher}:{digest}"


def list_games(optiscaler_dir: Path | None = None) -> list[dict]:
    """Discover installed games and their OptiScaler roots without writing or reading saves."""
    _ = optiscaler_dir  # retained for signature compatibility
    result: list[dict] = []
    for game in _steam_games() + _faugus_games():
        game_dir = game.pop("_game_dir")
        layout = resolve_optiscaler_layout(game_dir)
        matched = layout["effective_target"]
        entry = {
            "game_id": _game_id_for(game, game_dir),
            "name": game["name"],
            "launcher": game["launcher"],
            "game_dir": sanitize_text(str(game_dir)),
            "optiscaler_dir": matched,
            "effective_target": matched,
            "layout": layout["layout"],
            "has_optiscaler": layout["has_optiscaler"],
            "managed": layout["xefg_state"] in ("installed", "degraded"),
            "xefg_state": layout["xefg_state"],
            "libxess_status": layout["libxess_status"],
            "libxess_version": layout["libxess_version"],
            "candidates": layout["candidates"],
        }
        for key in ("appid", "gameid"):
            if game.get(key):
                entry[key] = game[key]
        result.append(entry)
    result.sort(key=lambda item: (item["name"].casefold(), item["launcher"], str(item.get("gameid", ""))))
    return result


def _format_games_text(games: list[dict]) -> str:
    if not games:
        return "Nenhum jogo instalado detectado nos caminhos conhecidos (Steam/Faugus)."
    lines = [f"Jogos detectados ({len(games)}) — somente leitura:"]
    for game in games:
        opti = f"OptiScaler: {game['optiscaler_dir']}" if game["has_optiscaler"] else "sem OptiScaler"
        managed = " [gerenciado]" if game["managed"] else ""
        ident = f" appid={game['appid']}" if game.get("appid") else (f" id={game['gameid']}" if game.get("gameid") else "")
        lines.append(f"  - {game['name']} ({game['launcher']}{ident}) — {game['game_dir']} — {opti}{managed}")
    return "\n".join(lines)


def _status_report(args) -> tuple[int, dict, str]:
    explicit = Path(args.optiscaler_dir).expanduser() if getattr(args, "optiscaler_dir", None) else None
    entries = []
    roots: list[tuple[str, Path]] = []
    if explicit is not None:
        roots.append(("explicit", validate_optiscaler_root(explicit)))
    else:
        env = detect_environment()
        seen_roots: set[str] = set()
        for item in env["optiscaler_objects"]:
            layout = resolve_optiscaler_layout(item["path_obj"])
            if layout["effective_target_raw"]:
                resolved_root = Path(layout["effective_target_raw"])
            else:
                resolved_root = item["path_obj"]
            key = str(resolved_root)
            if key in seen_roots:
                continue
            seen_roots.add(key)
            roots.append((item["origin"], resolved_root))
    if not roots:
        text = "Nenhuma instalação OptiScaler com OptiScaler.ini encontrada; use --optiscaler-dir PATH."
    else:
        text_lines = []
        for origin, root in roots[:16]:
            label = sanitize_text(str(root))
            state = None
            load_error = None
            try:
                state = load_state(root)
            except DistError as exc:
                load_error = str(exc)
            has_journal = _journal_file(root).is_file()
            libxess = None
            lib_error = None
            try:
                _, libxess = find_libxess(root)
            except DistError as exc:
                lib_error = str(exc)
            problems: list[str] = []
            if load_error:
                problems.append(load_error)
            elif state is None:
                problems.append("nenhuma instalação gerenciada")
            else:
                problems.extend(verify_current_managed(root, state))
            if has_journal:
                problems.append("journal de transação pendente")
            if lib_error and state is not None:
                problems.append(lib_error)
            installed = state is not None and not load_error and not problems and not has_journal
            rc = 0
            if state is not None and (problems or has_journal):
                rc = 1
            entry = {
                "origin": origin,
                "path": label,
                "status": "ok" if installed else ("not_installed" if state is None and not load_error else "degraded"),
                "managed": state is not None,
                "version": state.get("version") if state else None,
                "build_id": state.get("build_id") if state else None,
                "file_count": len(state.get("files", {})) if state else 0,
                "journal_pending": has_journal,
                "libxess_fg": libxess,
                "problems": problems[:20],
            }
            if state and state.get("edition"):
                entry["edition"] = state["edition"]
            if state and state.get("provenance"):
                entry["provenance"] = state["provenance"]
            entries.append({"entry": entry, "rc": rc})
            text_lines.append(f"{label}: {entry['status']}"
                              + (f" versão {entry['version']} build {entry['build_id']} arquivos {entry['file_count']}" if state else "")
                              + (f"; libxess_fg {libxess}" if libxess else "")
                              + (f"; problemas: {'; '.join(problems[:5])}" if entry["problems"] and state else ""))
            if lib_error and state is None:
                entry["libxess_error"] = lib_error
        text = "\n".join(text_lines)
    rc = max((item["rc"] for item in entries), default=0)
    payload = {"tool": TOOL_NAME, "version": VERSION,
               "edition_public_version": PERSONAL_EDITION_PUBLIC_VERSION,
               "edition_tools_version": PERSONAL_EDITION_TOOLS_VERSION,
               "exit_code": rc,
               "installations": [item["entry"] for item in entries], "text": text}
    return rc, payload, text


def _print_help() -> None:
    print(f"""{TOOL_NAME} {VERSION}

Uso:
  ./install.sh                         modo interativo orientado (sem alterações automáticas)
  ./install.sh --doctor                diagnóstico do ambiente (somente leitura)
  ./install.sh --detect | --diagnose   aliases de --doctor (somente leitura)
  ./install.sh --status                estado da instalação (somente leitura)
  ./install.sh --list-profiles         lista perfis e overrides documentados
  ./install.sh --list-games            lista jogos Steam/Faugus e OptiScaler (somente leitura)
  ./install.sh --dry-run [--install]   simula a operação sem escrever nada
  ./install.sh --install               instala em um OptiScaler selecionado
  ./install.sh --verify                verifica uma instalação gerenciada
  ./install.sh --update                atualiza preservando configurações pessoais
  ./install.sh --rollback              restaura o snapshot anterior
  ./install.sh --uninstall             remove apenas arquivos gerenciados
  ./install.sh --version               mostra a versão

Opções:
  --optiscaler-dir PATH    pasta do OptiScaler (contém OptiScaler.ini)
  --game-dir PATH          pasta do jogo (usada apenas para detecção/leitura)
  --adopt-existing         assume somente arquivos idênticos ao manifesto na instalação
  --repair                 reparo transacional sem perda de dados (somente com --install)
  --expected-state-fingerprint HEX  recusa executar se o estado mudou após a pré-visualização
  --payload-dir DIR        pacote de payload local com manifest.json
  --payload-archive ZIP    pacote de payload local em ZIP (extração segura)
  --deps-dir DIR           dependências locais fornecidas pelo usuário
  --mfg-unlocker PATH      MFGUnlocker-v1.7.3.zip ou MFGUnlocker.dll oficial local
  --offline                declara operação offline (o instalador nunca baixa nada)
  --non-interactive        não faz perguntas
  --yes                    confirma uma operação solicitada explicitamente
  --report FILE            grava relatório de diagnóstico/saída (sanitizado)
  --export-report FILE     alias de --report
  --json                   saída JSON em --doctor/--status/--list-profiles/--verify
  -h, --help               mostra esta ajuda

O instalador nunca baixa componentes, nunca aceita licenças de terceiros e nunca
modifica instalações reais de jogos sem que --optiscaler-dir seja informado.""")


def _interactive(args) -> int:
    optiscaler_dir = Path(args.optiscaler_dir) if args.optiscaler_dir else None
    game_dir = Path(args.game_dir) if args.game_dir else None
    env = detect_environment(optiscaler_dir, game_dir)
    candidates = env["optiscaler_objects"]
    print(f"{TOOL_NAME} {VERSION} — instalação orientada")
    print("Nenhuma alteração será feita sem sua confirmação.")
    if not candidates:
        print("[INFO] Nenhum OptiScaler encontrado nos caminhos conhecidos.")
        print("Informe a pasta que contém OptiScaler.ini com --optiscaler-dir PATH ou escolha uma pasta abaixo.")
        if not sys.stdin.isatty() or args.non_interactive:
            print("Use: ./install.sh --doctor  ou  ./install.sh --optiscaler-dir /caminho --install")
            return 0
        try:
            answer = input("Caminho do diretório do OptiScaler (ou Enter para sair): ").strip()
        except EOFError:
            return 0
        if not answer:
            return 0
        optiscaler_dir = Path(answer).expanduser()
    else:
        if len(candidates) == 1:
            path = candidates[0]["path"]
            print(f"[INFO] OptiScaler encontrado: {path}")
            if not sys.stdin.isatty() or args.non_interactive:
                print("Use --optiscaler-dir PATH com --install/--verify/--update/--rollback/--uninstall.")
                return 0
            try:
                if input("Usar este OptiScaler? [S/n]: ").strip().lower().startswith("n"):
                    return 0
            except EOFError:
                return 0
            optiscaler_dir = candidates[0]["path_obj"]
        else:
            print("OptiScaler encontrados:")
            for index, item in enumerate(candidates, 1):
                print(f"  [{index}] {item['path']}")
            if not sys.stdin.isatty() or args.non_interactive:
                print("Use --optiscaler-dir PATH para escolher um deles.")
                return 0
            try:
                choice = input("Número do OptiScaler (ou Enter para sair): ").strip()
            except EOFError:
                return 0
            if not choice:
                return 0
            try:
                index = int(choice) - 1
                if not 0 <= index < len(candidates):
                    raise IndexError
                optiscaler_dir = candidates[index]["path_obj"]
            except (ValueError, IndexError):
                print("[ERRO] escolha inválida.")
                return 2
    if optiscaler_dir is None:
        return 0
    try:
        root = validate_optiscaler_root(optiscaler_dir)
        state = load_state(root)
    except DistError as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1
    print(f"[INFO] OptiScaler selecionado: {display_path(root)}")
    print(f"[INFO] Estado: {'instalado ' + state['version'] if state else 'sem instalação gerenciada'}")
    if not sys.stdin.isatty() or args.non_interactive:
        print("Use --install, --verify, --update, --rollback ou --uninstall.")
        return 0
    options = ["Verificar instalação"] if state else []
    options.append("Instalar/Atualizar")
    if state:
        options += ["Rollback", "Desinstalar"]
    options.append("Sair")
    for index, label in enumerate(options, 1):
        print(f"  [{index}] {label}")
    try:
        answer = input("Escolha: ").strip()
        label = options[int(answer) - 1] if answer.isdigit() and 1 <= int(answer) <= len(options) else "Sair"
    except (EOFError, ValueError):
        return 0
    common = argparse.Namespace(**vars(args))
    common.optiscaler_dir = str(root)
    if label == "Sair":
        return 0
    if label == "Verificar instalação":
        rc, _, _ = do_verify(root)
        return rc
    if label == "Instalar/Atualizar":
        action = "update" if state else "install"
        try:
            confirm = input(f"Confirmar {action} em {display_path(root)}? [s/N]: ").strip().lower()
        except EOFError:
            return 0
        if confirm not in ("s", "sim", "y", "yes"):
            print("[INFO] Cancelado.")
            return 0
        return _run_action(action, root, common, dry_run=bool(getattr(args, "dry_run", False)))
    if label == "Rollback":
        try:
            confirm = input("Confirmar rollback? [s/N]: ").strip().lower()
        except EOFError:
            return 0
        if confirm not in ("s", "sim", "y", "yes"):
            return 0
        try:
            return _run_action("rollback", root, common, dry_run=args.dry_run)
        except DistError as exc:
            print(f"[ERRO] {exc}", file=sys.stderr)
            return 1
    if label == "Desinstalar":
        try:
            confirm = input("Confirmar desinstalação dos arquivos gerenciados? [s/N]: ").strip().lower()
        except EOFError:
            return 0
        if confirm not in ("s", "sim", "y", "yes"):
            return 0
        try:
            return _run_action("uninstall", root, common, dry_run=args.dry_run)
        except DistError as exc:
            print(f"[ERRO] {exc}", file=sys.stderr)
            return 1
    return 0


def _run_action(action: str, root: Path, args, dry_run: bool) -> int:
    work_parent = Path(tempfile.mkdtemp(prefix="xefg-install-work-"))
    try:
        resolved = None
        manifest = None
        if action in ("install", "update"):
            manifest, resolved, _, _ = _resolve_payload(args, work_parent)
        else:
            # For uninstall/rollback we still allow optional payload args to be validated? No need.
            resolved = None
        repair = bool(getattr(args, "repair", False))
        expected_fp = getattr(args, "expected_state_fingerprint", None)
        if dry_run:
            _validate_state_root_safety(root)
            _verify_expected_fingerprint(root, expected_fp)
            state_root = _state_root(root)
            if action == "install" and repair:
                assert resolved is not None
                plan = build_repair_plan(root, resolved.manifest, adopt_existing=bool(getattr(args, "adopt_existing", False)))
                if plan["mode"] == "noop_intact":
                    print(f"[INFO] Simulação (--dry-run) de reparo transacional em {display_path(root)}:")
                    print("  - instalação já íntegra e atualizada (idempotente; nenhuma escrita)")
                    print("[OK] Simulação concluída; nenhuma alteração foi feita.")
                    return 0
                if not plan["can_repair"]:
                    raise DistError(plan["reason"] or "reparo recusado por segurança")
                all_rels = sorted(set(resolved.files) | set(plan["present_files"]))
                check_target_permissions(root, all_rels, state_exists=state_root.exists())
                needed_space = sum(info["size"] for info in resolved.files.values()) * 2
                needed_space += sum(
                    info["size"] for rel, info in plan["present_files"].items()
                    if rel not in resolved.files or resolved.files[rel]["sha256"] != info["sha256"]
                )
                check_free_space(root, needed_space)
                print(f"[INFO] Simulação (--dry-run) de reparo transacional (--repair) em {display_path(root)}:")
                for rel in plan["missing_files"][:20]:
                    print(f"  - restaurar ausente {rel}")
                if len(plan["missing_files"]) > 20:
                    print(f"  - ... e mais {len(plan['missing_files']) - 20} arquivo(s) ausente(s)")
                print(f"  - manter/atualizar {len(resolved.files)} arquivos ({resolved.manifest['version']} / {resolved.manifest['build_id']})")
                if plan["rollback_note"]:
                    print(f"  - rollback pós-reparo: {plan['rollback_note']}")
                print("[OK] Simulação concluída; nenhuma alteração foi feita.")
                return 0
            state = load_state(root)
            if _journal_file(root).exists():
                raise DistError("instalação interrompida detectada; execute --install, --update ou --rollback para recuperar")
            state_root_exists = state_root.exists()
            if action == "install":
                if state is not None:
                    assert resolved is not None
                    tr = classify_transition(state, resolved.manifest)
                    if tr["code"] != "identical":
                        if tr["code"] in ("downgrade", "same_version_different_build",
                                          "divergent_content", "unknown_version", "incompatible_edition"):
                            raise DistError(f"instalação recusada ({tr['code']}): {tr['reason_pt']}")
                        raise DistError("instalação existente detectada; use --update para atualizar")
                    problems = verify_current_managed(root, state)
                    if problems:
                        raise DistError("instalação existente com arquivos modificados: " + "; ".join(problems[:5]))
                elif resolved is not None:
                    tr = classify_transition(None, resolved.manifest)
                    if not tr["allow_install"]:
                        raise DistError(f"instalação recusada ({tr['code']}): {tr['reason_pt']}")
                    adopted = (_discover_unmanaged_state(root, resolved.manifest)
                               if getattr(args, "adopt_existing", False) else None)
                    _check_conflicts_for_new_paths(root, resolved, adopted)
                    if adopted is not None:
                        lines = [f"criar {rel}" for rel in sorted(resolved.files) if rel not in adopted["files"]]
                        if not lines:
                            lines = [f"adotar instalação existente ({len(adopted['files'])} arquivos idênticos)"]
                        check_target_permissions(root, list(resolved.files), state_exists=state_root_exists)
                        print(f"[INFO] Simulação (--dry-run) de install (--adopt-existing, {len(adopted['files'])} arquivos atuais) em {display_path(root)}:")
                        for line in lines[:50]:
                            print(f"  - {line}")
                        if len(lines) > 50:
                            print(f"  - ... e mais {len(lines) - 50} ação(ões)")
                        print("[OK] Simulação concluída; nenhuma alteração foi feita.")
                        return 0
                rels = list(resolved.files) if resolved else []
                check_target_permissions(root, rels, state_exists=state_root_exists)
            elif action == "update":
                if state is None:
                    raise DistError("nenhuma instalação gerenciada encontrada; use --install")
                problems = verify_current_managed(root, state)
                if problems:
                    raise DistError("arquivos gerenciados modificados ou ausentes: " + "; ".join(problems[:5]))
                assert resolved is not None
                tr = classify_transition(state, resolved.manifest)
                if tr["code"] not in ("identical", "upgrade"):
                    raise DistError(f"atualização recusada ({tr['code']}): {tr['reason_pt']}")
                if tr["code"] == "upgrade":
                    _check_conflicts_for_new_paths(root, resolved, state)
                check_target_permissions(root, list(resolved.files), state_exists=state_root_exists)
            elif action in ("uninstall", "rollback"):
                if state is None:
                    raise DistError("nenhuma instalação gerenciada encontrada")
                _reverse_transaction(root, state, uninstall=action == "uninstall", dry_run=True)
            lines = plan_actions(root, action, resolved, state)
            print(f"[INFO] Simulação (--dry-run) de {action} em {display_path(root)}:")
            for line in lines[:50]:
                print(f"  - {line}")
            if len(lines) > 50:
                print(f"  - ... e mais {len(lines) - 50} ação(ões)")
            print("[OK] Simulação concluída; nenhuma alteração foi feita.")
            return 0
        if action == "install":
            assert resolved is not None
            return do_install(root, resolved,
                              adopt_existing=bool(getattr(args, "adopt_existing", False)),
                              repair=repair,
                              expected_fingerprint=expected_fp)
        if action == "update":
            assert resolved is not None
            return do_update(root, resolved, expected_fingerprint=expected_fp)
        if action == "uninstall":
            return do_uninstall(root, expected_fingerprint=expected_fp)
        if action == "rollback":
            return do_rollback(root, expected_fingerprint=expected_fp)
        raise DistError(f"ação desconhecida: {action}")
    finally:
        shutil.rmtree(work_parent, ignore_errors=True)


def _main(argv=None) -> int:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("-h", "--help", action="store_true")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--doctor", action="store_true")
    parser.add_argument("--detect", action="store_true")
    parser.add_argument("--diagnose", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--list-profiles", action="store_true")
    parser.add_argument("--list-games", action="store_true")
    parser.add_argument("--inspect-target")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--update", action="store_true")
    parser.add_argument("--rollback", action="store_true")
    parser.add_argument("--uninstall", action="store_true")
    parser.add_argument("--optiscaler-dir")
    parser.add_argument("--game-dir")
    parser.add_argument("--payload-dir")
    parser.add_argument("--payload-archive")
    parser.add_argument("--deps-dir")
    parser.add_argument("--mfg-unlocker")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--adopt-existing", action="store_true")
    parser.add_argument("--repair", action="store_true")
    parser.add_argument("--expected-state-fingerprint")
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--report")
    parser.add_argument("--export-report")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    if args.help:
        _print_help()
        return 0
    if args.version:
        print(f"{TOOL_NAME} {VERSION}")
        return 0
    if args.report and args.export_report:
        print("[ERRO] Use apenas --report ou --export-report.", file=sys.stderr)
        return 2
    if args.export_report:
        args.report = args.export_report
    if args.report and (Path(args.report).is_symlink() or Path(args.report).exists()):
        raise DistError("relatório exige um arquivo novo")
    if args.list_profiles:
        return _list_profiles(args.json)
    if args.inspect_target is not None:
        raw_target = args.inspect_target
        if not raw_target:
            print("[ERRO] --inspect-target exige um caminho.", file=sys.stderr)
            return 2
        payload = inspect_target(Path(raw_target).expanduser())
        raw_json = json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False)
        if args.json:
            print(raw_json)
        else:
            lines = [
                f"Layout: {payload['layout']}",
                f"Pasta do jogo: {payload['game_dir']}",
                f"Alvo efetivo: {payload['effective_target'] or '—'}",
                f"Estado XeFG: {payload['xefg_state']}",
                f"libxess_fg.dll: {payload['libxess_status']}"
                + (f" ({payload['libxess_version']})" if payload["libxess_version"] else ""),
                f"Kit pessoal: {payload['kit']['status']}"
                + (f" ({payload['kit']['version']} / {payload['kit']['build_id']})" if payload["kit"]["version"] else ""),
            ]
            if payload["blocking_reason"]:
                lines.append(f"Bloqueio: {payload['blocking_reason']}")
            if payload["action_hint"]:
                lines.append(f"Sugestão: {payload['action_hint']}")
            print("\n".join(lines))
        if args.report:
            _write_report(Path(args.report), sanitize_text(raw_json))
        return 0
    if args.list_games:
        try:
            explicit = Path(args.optiscaler_dir).expanduser() if args.optiscaler_dir else None
            if explicit is not None:
                explicit = validate_optiscaler_root(explicit)
            games = list_games(explicit)
            as_json = _json_payload({"tool": TOOL_NAME, "version": VERSION, "games": games})
            if args.json:
                print(as_json)
                rendered = as_json
            else:
                rendered = _format_games_text(games)
                print(rendered)
            if args.report:
                _write_report(Path(args.report), as_json if args.json else rendered)
            return 0
        except DistError as exc:
            print(f"[ERRO] {exc}", file=sys.stderr)
            return 1
    if args.status:
        try:
            rc, payload, text = _status_report(args)
        except DistError as exc:
            print(f"[ERRO] {exc}", file=sys.stderr)
            return 1
        print(_json_payload(payload) if args.json else text)
        if args.report:
            _write_report(Path(args.report), _json_payload(payload) if args.json else text)
        return rc
    if args.offline:
        print("[INFO] Modo offline: nenhum download será realizado.")
    if args.doctor or args.detect or args.diagnose:
        rc, data, text = build_doctor_report(args)
        if args.json:
            env = {key: value for key, value in data["environment"].items() if key != "optiscaler_objects"}
            rendered = _json_payload({
                "tool": TOOL_NAME, "version": VERSION, "exit_code": rc,
                "payload_available": data["payload_available"],
                "presentation_policy": data["presentation_policy"],
                "presentation_backend_detail": data["environment"]["session"].get("presentation_backend_detail"),
                "vkd3d_handoff": data["vkd3d_handoff"],
                "edition": data["edition"],
                "personal_recommendation": data["personal_recommendation"],
                "environment": env, "text": text,
            })
            print(rendered)
        else:
            rendered = text
            print(text)
        if args.report:
            _write_report(Path(args.report), rendered)
        return rc
    actions = [name for name in ("install", "verify", "update", "rollback", "uninstall")
               if getattr(args, name)]
    if args.dry_run and not actions and not args.optiscaler_dir:
        try:
            return _interactive(args)
        except DistError as exc:
            print(f"[ERRO] {exc}", file=sys.stderr)
            return 1
    if args.dry_run and not actions:
        args.install = True
        actions = ["install"]
    if len(actions) > 1:
        print("[ERRO] Escolha apenas uma operação por vez.", file=sys.stderr)
        return 2
    if actions and args.dry_run and actions[0] == "verify":
        print("[ERRO] --dry-run não se aplica a --verify.", file=sys.stderr)
        return 2
    if args.repair and (not actions or actions[0] != "install"):
        print("[ERRO] --repair exige --install.", file=sys.stderr)
        return 2
    if args.repair and args.adopt_existing:
        print("[ERRO] Use apenas --repair ou --adopt-existing.", file=sys.stderr)
        return 2
    if not actions:
        try:
            return _interactive(args)
        except DistError as exc:
            print(f"[ERRO] {exc}", file=sys.stderr)
            return 1
    action = actions[0]
    if action == "verify":
        if not args.optiscaler_dir:
            print("[ERRO] --verify exige --optiscaler-dir PATH.", file=sys.stderr)
            return 2
        try:
            root = validate_optiscaler_root(Path(args.optiscaler_dir))
        except DistError as exc:
            # For verify still show a clear error but allow root existing with missing OptiScaler.ini?
            print(f"[ERRO] {exc}", file=sys.stderr)
            return 1
        rc, errors, state = do_verify(root, quiet=args.json)
        if args.json:
            report = {
                "action": "verify", "target": sanitize_text(str(root)), "exit_code": rc,
                "version": state.get("version") if state else None,
                "build_id": state.get("build_id") if state else None,
                "file_count": len(state.get("files", {})) if state else 0,
                "errors": errors,
            }
            rendered = _json_payload(report)
            print(rendered)
            if args.report:
                _write_report(Path(args.report), rendered)
        elif args.report:
            report = {
                "action": "verify", "target": sanitize_text(str(root)), "exit_code": rc,
                "version": state.get("version") if state else None,
                "build_id": state.get("build_id") if state else None,
            }
            _write_report(Path(args.report), json.dumps(report, indent=2, ensure_ascii=False))
        return rc
    # Mutating actions require explicit target; never guess in non-interactive mode.
    if not args.optiscaler_dir:
        if args.non_interactive or not sys.stdin.isatty():
            print("[ERRO] informe --optiscaler-dir PATH para a operação solicitada.", file=sys.stderr)
            return 2
        return _interactive(args)
    try:
        root = validate_optiscaler_root(Path(args.optiscaler_dir))
        if args.game_dir:
            game = Path(args.game_dir).expanduser()
            if not game.is_dir():
                raise DistError(f"diretório do jogo não encontrado: {display_path(game)}")
        if action in ("install", "update"):
            try:
                _, version = find_libxess(root)
                print(f"[INFO] libxess_fg.dll compatível detectado: {version}")
            except DistError:
                # resolve payload errors first if any? Keep dependency error clear.
                raise
        rc = _run_action(action, root, args, dry_run=args.dry_run)
        if args.report:
            report = {"action": action, "target": sanitize_text(str(root)), "exit_code": rc}
            _write_report(Path(args.report), json.dumps(report, indent=2, ensure_ascii=False))
        return rc
    except DistError as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        if args.report:
            error_payload = json.dumps(
                {"action": action, "target": sanitize_text(str(args.optiscaler_dir)),
                 "exit_code": 1, "error": str(exc)}, indent=2, ensure_ascii=False)
            _write_report(Path(args.report), _json_payload(json.loads(error_payload)))
        return 1
    except (OSError, ValueError, KeyError, struct.error, zipfile.BadZipFile) as exc:
        print(f"[ERRO] Falha inesperada: {exc}", file=sys.stderr)
        return 1


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args and args[0] in ("--prepare-online", "--prepare-with-optiscaler"):
        if len(args) != 2 or args[1].startswith("-"):
            print("Uso: --prepare-online PASTA ou --prepare-with-optiscaler PASTA", file=sys.stderr)
            return 2
        import online_setup
        try:
            online_setup.prepare(Path(args[1]), args[0] == "--prepare-with-optiscaler")
            return 0
        except Exception as exc:
            print(f"[ERRO] {exc}", file=sys.stderr)
            return 1
    try:
        return _main(argv)
    except DistError as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
