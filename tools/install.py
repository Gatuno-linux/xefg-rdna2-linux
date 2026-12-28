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
MANIFEST_SCHEMA = 1
STATE_SCHEMA = 1
JOURNAL_SCHEMA = 1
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

BUILD_ID_RE = re.compile(r"^[0-9a-f]{12}$")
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


def validate_optiscaler_root(path: Path) -> Path:
    try:
        root = path.resolve(strict=True)
    except OSError as exc:
        raise DistError(f"diretório do OptiScaler não encontrado: {display_path(path)}") from exc
    if not root.is_dir():
        raise DistError(f"caminho do OptiScaler não é diretório: {display_path(path)}")
    ini = root / "OptiScaler.ini"
    if ini.is_symlink():
        raise DistError(f"link simbólico inesperado em {display_path(ini)}")
    if ini.is_file():
        if ini.stat().st_size == 0:
            raise DistError(f"OptiScaler.ini vazio em {display_path(root)}")
        sub = root / "OptiScaler"
        if (not (root / "libxess_fg.dll").exists()
                and not sub.is_symlink()
                and sub.is_dir()
                and (sub / "libxess_fg.dll").is_file()):
            return sub.resolve(strict=True)
        return root
    parent_ini = root.parent / "OptiScaler.ini"
    if root.name.lower() == "optiscaler" and not parent_ini.is_symlink() and parent_ini.is_file():
        if parent_ini.stat().st_size == 0:
            raise DistError(f"OptiScaler.ini vazio em {display_path(root.parent)}")
        return root
    raise DistError(
        f"OptiScaler.ini não encontrado em {display_path(root)}. "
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
                src = _safe_file_from_root(deps_dir, rel, "arquivo de dependência local")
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


def _backup_previous_files(target: Path, state_root: Path, txid: str,
                           prev_state: dict | None, next_files: dict) -> tuple[Path, int]:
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
    if prev_state:
        atomic_write_json(backup_dir / "previous.json", prev_state)
        for rel, info in sorted(prev_state["files"].items()):
            nxt = next_files.get(rel)
            if nxt and nxt["sha256"] == info["sha256"] and nxt["size"] == info["size"]:
                continue
            src = target / rel
            if src.is_symlink() or not src.is_file():
                raise DistError(f"arquivo anterior ausente ou inválido para backup: {rel}")
            if sha256_file(src) != info["sha256"]:
                raise DistError(f"arquivo gerenciado modificado manualmente: {rel}")
            dest = files_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            with dest.open("rb") as saved:
                os.fsync(saved.fileno())
            _sync_dir(dest.parent)
            if sha256_file(dest) != info["sha256"]:
                raise DistError(f"falha ao copiar backup de {rel}")
            total += info["size"]
    else:
        atomic_write_json(backup_dir / "previous.json", None)
    return backup_dir, total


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


def _apply_file(target: Path, rel: str, source: Path, expected_size: int, expected_sha: str) -> None:
    dest = _assert_no_symlink_components(target, rel)
    if dest.is_symlink():
        raise DistError(f"link simbólico inesperado no destino: {rel}")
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
        os.chmod(tmp, 0o644)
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


def recover_interrupted(target: Path) -> bool:
    """Restore the previous state if a journal from an interrupted apply exists."""
    journal_path = _journal_file(target)
    if journal_path.is_symlink():
        raise DistError(f"journal de instalação é link simbólico inesperado: {display_path(journal_path)}")
    if not journal_path.exists():
        return False
    data = _loads_json_bounded(journal_path, MAX_MANIFEST_BYTES, "journal de instalação")
    if not isinstance(data, dict) or data.get("schema") != JOURNAL_SCHEMA:
        raise DistError("journal de instalação inválido; intervenção manual necessária")
    txid = data.get("txid")
    if not isinstance(txid, str) or not TXID_RE.fullmatch(txid):
        raise DistError("journal de instalação com transação inválida")
    previous = data.get("previous")
    if previous is not None:
        previous = _validate_state(previous, "estado anterior do journal")
    next_files = data.get("files")
    if not isinstance(next_files, dict):
        raise DistError("journal de instalação sem mapa de arquivos")
    state_root = _state_root(target)
    if state_root.is_symlink() or (state_root.exists() and not state_root.is_dir()):
        raise DistError(f"estado da instalação inseguro: {display_path(state_root)}")
    backup_dir = state_root / "backups" / txid
    stage_dir = state_root / f"staging-{txid}"
    for suspicious in (state_root / "backups", backup_dir, backup_dir / "files", stage_dir):
        if suspicious.is_symlink():
            raise DistError(f"link simbólico inesperado na recuperação: {display_path(suspicious)}")
    print("[AVISO] Instalação interrompida detectada; restaurando o estado anterior de forma consistente.")
    prev_files = previous["files"] if previous else {}
    # Validate the entire recovery plan before touching any live files.
    remove = []
    restore = []
    for rel in sorted(prev_files.keys() | next_files.keys()):
        _check_rel_path(rel, "journal.files")
        if not is_managed_rel(rel):
            raise DistError(f"journal contém caminho fora da área gerenciada: {rel}")
        dest = _assert_no_symlink_components(target, rel)
        old = prev_files.get(rel)
        if dest.exists():
            if not dest.is_file():
                raise DistError(f"destino inesperado durante recuperação: {rel}")
            digest = sha256_file(dest)
            if old and digest == old["sha256"]:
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
            restore.append((rel, backup, old))
    for rel, backup, old in restore:
        _apply_file(target, rel, backup, old["size"], old["sha256"])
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
    for path in (stage_dir, backup_dir):
        if path.is_symlink():
            raise DistError(f"caminho de recuperação suspeito: {display_path(path)}")
        if path.exists():
            shutil.rmtree(path)
    if previous is None:
        _cleanup_empty_dirs(target, list(next_files))
        _remove_state_dir_if_empty(target)
    print("[OK] Recuperação da instalação interrompida concluída.")
    return True


def _write_journal(target: Path, txid: str, previous: dict | None, next_files: dict) -> None:
    state_root = _state_root(target)
    state_root.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema": JOURNAL_SCHEMA,
        "txid": txid,
        "previous": previous,
        "files": {rel: {"size": info["size"], "sha256": info["sha256"]}
                  for rel, info in next_files.items()},
        "written_at": utc_now(),
    }
    atomic_write_json(_journal_file(target), payload)


def _cleanup_old_backups(state_root: Path, keep_txid: str) -> None:
    backups = state_root / "backups"
    if backups.is_symlink() or not backups.is_dir():
        return
    for child in backups.iterdir():
        if TXID_RE.fullmatch(child.name) and child.name != keep_txid and child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
    if not any(True for _ in backups.iterdir()):
        with contextlib.suppress(OSError):
            backups.rmdir()


def apply_transaction(target: Path, prev_state: dict | None, resolved: ResolvedSources,
                      expected_txid: str | None = None, *, reverse: bool = False) -> dict:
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
    needed_space = sum(info["size"] for info in next_files_map.values())
    if prev_state:
        needed_space += sum(info["size"] for rel, info in prev_state["files"].items()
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
        _backup_previous_files(target, state_root, txid, prev_state, next_files_map)
        for directory, _, _ in os.walk(backup_dir, topdown=False):
            _sync_dir(Path(directory))
        _sync_dir(backup_dir.parent)
        _sync_dir(target)
        _write_journal(target, txid, prev_state, next_files_map)
        journal_written = True
        _sync_dir(state_root)
        # Apply only files whose content changed (or all on first install).
        prev_files = prev_state["files"] if prev_state else {}
        for rel in sorted(next_files_map):
            info = next_files_map[rel]
            old = prev_files.get(rel)
            dest = target / rel
            if old and old["sha256"] == info["sha256"] and old["size"] == info["size"]:
                if dest.is_file() and not dest.is_symlink() and sha256_file(dest) == info["sha256"]:
                    continue
            _apply_file(target, rel, staged[rel], info["size"], info["sha256"])
        # Remove files managed by the previous state that are no longer part of the payload.
        for rel in sorted(prev_files):
            if rel in next_files_map:
                continue
            dest = _assert_no_symlink_components(target, rel)
            if dest.is_symlink():
                raise DistError(f"link simbólico inesperado ao remover arquivo antigo: {rel}")
            if dest.exists():
                if not dest.is_file():
                    raise DistError(f"arquivo antigo não regular: {rel}")
                dest.unlink()
                _sync_dir(dest.parent)
        # Verify all final files before committing state.
        for rel, info in next_files_map.items():
            dest = target / rel
            if dest.is_symlink() or not dest.is_file():
                raise DistError(f"arquivo ausente após instalação: {rel}")
            if dest.stat().st_size != info["size"] or sha256_file(dest) != info["sha256"]:
                raise DistError(f"verificação pós-escrita falhou para {rel}")
        state = {
            "schema": STATE_SCHEMA,
            "name": manifest["name"],
            "version": manifest["version"],
            "build_id": manifest["build_id"],
            "installed_at": utc_now(),
            "files": next_files_map,
            "rollback": None if reverse else {"txid": txid},
        }
        if reverse and not next_files_map:
            _state_file(target).unlink()
        else:
            atomic_write_json(_state_file(target), state)
        # New intermediate directories must also reach disk before releasing the journal.
        parents = {parent for rel in next_files_map for parent in (target / rel).parents
                   if parent.is_relative_to(target)}
        for parent in sorted(parents, key=lambda item: len(item.parts), reverse=True):
            _sync_dir(parent)
        _sync_dir(state_root)
        _journal_file(target).unlink()
        committed = True
        _sync_dir(state_root)
        shutil.rmtree(stage_dir, ignore_errors=True)
        _cleanup_old_backups(state_root, "" if reverse else txid)
        if reverse:
            _cleanup_empty_dirs(target, list(prev_files.keys() - next_files_map.keys()))
            _remove_state_dir_if_empty(target)
        return state
    except BaseException as exc:
        if committed:
            raise DistError(f"transação aplicada, verifique persistência e limpeza: {exc}") from exc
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
    previous = None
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
        if rel not in current and dest.exists():
            raise DistError(f"arquivo não gerenciado no destino de rollback: {rel}")
        source = dest
        if current.get(rel, {}).get("sha256") != info["sha256"]:
            source = _assert_no_symlink_components(snapshot.parent, "files/" + rel)
            if not source.is_file() or sha256_file(source) != info["sha256"]:
                raise DistError(f"backup ausente ou corrompido para rollback de {rel}")
        sources[rel] = dict(info, path=rel, source_path=source)
    manifest = dict(previous or state, files=list(sources.values()))
    if dry_run:
        check_free_space(target, sum(f["size"] for f in desired.values()) +
                         sum(f["size"] for rel, f in current.items()
                             if desired.get(rel, {}).get("sha256") != f["sha256"]))
        return previous
    resolved = ResolvedSources(manifest, sources, [], target, False)
    restored = apply_transaction(target, state, resolved, reverse=True)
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
        if rel in prev_files:
            continue
        if dest.exists() or dest.is_symlink():
            raise DistError(
                f"arquivo existente não gerenciado no destino: {rel}. "
                "Nada foi sobrescrito; faça backup/remova o arquivo manualmente e tente novamente.")
    provider_dir = target / PROVIDER_PREFIX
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


def plan_actions(target: Path, action: str, resolved: ResolvedSources | None,
                 state: dict | None) -> list[str]:
    """Return human-readable plan lines without changing anything."""
    lines = []
    if action == "install":
        if state is not None and resolved is not None:
            if _state_matches_payload(state, resolved.manifest):
                return [f"reinstalar mesma versão {state['version']} (idempotente; nenhuma escrita)"]
            raise DistError("instalação existente detectada; use --update para atualizar")
        if resolved is None:
            raise DistError("payload ausente para planejar instalação")
        for rel in sorted(resolved.files):
            lines.append(f"criar {rel}")
    elif action == "update":
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada; use --install")
        if resolved is None:
            raise DistError("payload ausente para planejar atualização")
        if _state_matches_payload(state, resolved.manifest):
            return [f"atualizar para mesma versão {state['version']} (idempotente; nenhuma escrita)"]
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


def do_install(target: Path, resolved: ResolvedSources, adopt_existing: bool = False) -> int:
    with installation_lock(target):
        check_target_permissions(target, list(resolved.files), state_exists=(_state_file(target).exists()))
        recover_interrupted(target)
        state = load_state(target)
        if state is not None:
            if _state_matches_payload(state, resolved.manifest):
                problems = verify_current_managed(target, state)
                if problems:
                    raise DistError("instalação existente com arquivos modificados: " + "; ".join(problems[:5]))
                print(f"[OK] Versão {state['version']} já instalada e íntegra em {display_path(target)}; nada a fazer.")
                return 0
            raise DistError("instalação existente detectada; use --update para atualizar")
        adopted = _discover_unmanaged_state(target, resolved.manifest) if adopt_existing else None
        _check_conflicts_for_new_paths(target, resolved, adopted)
        check_target_permissions(target, list(resolved.files), state_exists=False)
        if adopted is not None:
            print(f"[INFO] Adotando instalação manual existente ({len(adopted['files'])} arquivos, "
                  f"build {adopted['build_id']}) com backup automático para rollback.")
        state = apply_transaction(target, adopted, resolved)
    print(f"[OK] Instalação concluída: {state['version']} (build {state['build_id']}) em {display_path(target)}")
    print(f"[INFO] {len(state['files'])} arquivos gerenciados; estado em {STATE_DIR_NAME}/state.json")
    return 0


def do_update(target: Path, resolved: ResolvedSources) -> int:
    with installation_lock(target):
        check_target_permissions(target, list(resolved.files), state_exists=(_state_file(target).exists()))
        recover_interrupted(target)
        state = load_state(target)
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada; use --install")
        problems = verify_current_managed(target, state)
        if problems:
            raise DistError("arquivos gerenciados modificados ou ausentes; atualização recusada: "
                            + "; ".join(problems[:5]))
        if _state_matches_payload(state, resolved.manifest):
            print(f"[OK] Versão {state['version']} já é a versão do payload; nenhuma alteração necessária.")
            return 0
        _check_conflicts_for_new_paths(target, resolved, state)
        new_state = apply_transaction(target, state, resolved)
    print(f"[OK] Atualização concluída: {state['version']} -> {new_state['version']} "
          f"(build {new_state['build_id']}) em {display_path(target)}")
    return 0


def do_uninstall(target: Path) -> int:
    with installation_lock(target):
        check_target_permissions(target, [], state_exists=(_state_file(target).exists()))
        recover_interrupted(target)
        state = load_state(target)
        if state is None:
            raise DistError("nenhuma instalação gerenciada encontrada para desinstalar")
        _reverse_transaction(target, state, uninstall=True)
        print(f"[OK] Desinstalação concluída: {len(state['files'])} arquivos gerenciados removidos "
              f"de {display_path(target)}; arquivos de terceiros preservados.")
        return 0


def do_rollback(target: Path) -> int:
    with installation_lock(target):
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
    text = "\n".join(lines)
    return rc, {"environment": env, "presentation_policy": env["presentation_policy"],
                "vkd3d_handoff": handoff,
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


def list_games(optiscaler_dir: Path | None = None) -> list[dict]:
    """Discover installed games and their OptiScaler roots without writing or reading saves."""
    env = detect_environment(optiscaler_dir)
    candidates = env.get("optiscaler_objects", [])
    result: list[dict] = []
    for game in _steam_games() + _faugus_games():
        game_dir = game.pop("_game_dir")
        matched = None
        for item in candidates:
            try:
                root = Path(item["path_obj"]).resolve()
                if root == game_dir or root.is_relative_to(game_dir):
                    matched = root
                    break
            except OSError:
                continue
        if matched is None:
            for possible in (game_dir / "OptiScaler", game_dir):
                ini = possible / "OptiScaler.ini"
                if ini.is_file() and not ini.is_symlink():
                    matched = possible.resolve()
                    break
        entry = {
            "name": game["name"],
            "launcher": game["launcher"],
            "game_dir": sanitize_text(str(game_dir)),
            "optiscaler_dir": sanitize_text(str(matched)) if matched else None,
            "has_optiscaler": matched is not None,
            "managed": bool(matched and (matched / STATE_DIR_NAME / "state.json").is_file()),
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
        for item in env["optiscaler_objects"]:
            roots.append((item["origin"], item["path_obj"]))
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
            entries.append({"entry": entry, "rc": rc})
            text_lines.append(f"{label}: {entry['status']}"
                              + (f" versão {entry['version']} build {entry['build_id']} arquivos {entry['file_count']}" if state else "")
                              + (f"; libxess_fg {libxess}" if libxess else "")
                              + (f"; problemas: {'; '.join(problems[:5])}" if entry["problems"] and state else ""))
            if lib_error and state is None:
                entry["libxess_error"] = lib_error
        text = "\n".join(text_lines)
    rc = max((item["rc"] for item in entries), default=0)
    payload = {"tool": TOOL_NAME, "version": VERSION, "exit_code": rc,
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
        if dry_run:
            state = load_state(root)
            if _journal_file(root).exists():
                raise DistError("instalação interrompida detectada; execute --install, --update ou --rollback para recuperar")
            state_root_exists = _state_root(root).exists()
            if action == "install":
                if state is not None:
                    if resolved is None or not _state_matches_payload(state, resolved.manifest):
                        raise DistError("instalação existente detectada; use --update para atualizar")
                    problems = verify_current_managed(root, state)
                    if problems:
                        raise DistError("instalação existente com arquivos modificados: " + "; ".join(problems[:5]))
                elif resolved is not None:
                    adopted = (_discover_unmanaged_state(root, resolved.manifest)
                               if getattr(args, "adopt_existing", False) else None)
                    _check_conflicts_for_new_paths(root, resolved, adopted)
                    if adopted is not None:
                        lines = plan_actions(root, "update", resolved, adopted)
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
                if resolved is not None and not _state_matches_payload(state, resolved.manifest):
                    _check_conflicts_for_new_paths(root, resolved, state)
                check_target_permissions(root, list(resolved.files) if resolved else list(state["files"]),
                                         state_exists=state_root_exists)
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
            return do_install(root, resolved, adopt_existing=bool(getattr(args, "adopt_existing", False)))
        if action == "update":
            assert resolved is not None
            return do_update(root, resolved)
        if action == "uninstall":
            return do_uninstall(root)
        if action == "rollback":
            return do_rollback(root)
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
    try:
        return _main(argv)
    except DistError as exc:
        print(f"[ERRO] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
