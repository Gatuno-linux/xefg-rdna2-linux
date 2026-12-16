#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Coletor somente leitura do ambiente Linux para ensaios XeFG RDNA 2.
# Não altera configurações da máquina, não usa sudo e não seleciona card1 implicitamente.

set -euo pipefail

# Caminhos configuráveis para testes com fixtures (padrão: sistema real)
SYS_DRM="${RDNA2_INV_SYS_DRM:-/sys/class/drm}"
SYS_CPUFREQ="${RDNA2_INV_SYS_CPUFREQ:-/sys/devices/system/cpu/cpu0/cpufreq/scaling_governor}"
SYS_SCHED_EXT="${RDNA2_INV_SYS_SCHED_EXT:-/sys/kernel/sched_ext}"
COMPAT_DIRS="${RDNA2_INV_COMPAT_DIRS:-${HOME:-}/.steam/root/compatibilitytools.d:/usr/share/steam/compatibilitytools.d}"
MANGOHUD_CONF="${RDNA2_INV_MANGOHUD_CONF:-${HOME:-}/.config/MangoHud/MangoHud.conf}"
CACHY_GAMES_CONF="${RDNA2_INV_CACHY_GAMES_CONF:-${HOME:-}/.config/cachy-game/games.conf}"

TARGET_PCI="${RDNA2_INV_PCI:-}"
TARGET_VENDOR_DEVICE="${RDNA2_INV_VENDOR_DEVICE:-}"
REQUIRE_TARGET=0

usage() {
    cat <<'EOF'
Uso: rdna2-inventory.sh [opções]

Coletor somente leitura do ambiente Linux (GPU/PCI, Vulkan/Mesa, Proton/VKD3D,
compositor/monitor, limites de FPS e ferramentas). Filtra seriais, títulos de
janelas e caminhos pessoais.

Opções:
  --pci <0000:bb:dd.f>        Seleciona explicitamente a GPU pelo endereço PCI.
  --vendor-device <vvvv:dddd> Seleciona a GPU pelo par vendor:device (ex.: 1002:73a5).
  --require-target            Retorna código 2 se a GPU alvo estiver ausente ou ambígua.
  -h, --help                  Mostra esta ajuda.
EOF
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --pci)
            if [[ $# -lt 2 ]]; then
                echo "Erro: --pci exige um argumento" >&2
                exit 2
            fi
            TARGET_PCI="$2"
            shift 2
            ;;
        --vendor-device)
            if [[ $# -lt 2 ]]; then
                echo "Erro: --vendor-device exige um argumento" >&2
                exit 2
            fi
            TARGET_VENDOR_DEVICE="$2"
            shift 2
            ;;
        --require-target)
            REQUIRE_TARGET=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Erro: opção desconhecida: $1" >&2
            usage >&2
            exit 2
            ;;
    esac
done

normalize_hex_id() {
    local val="${1,,}"
    val="${val#0x}"
    printf '%s' "$val"
}

normalize_vendor_device() {
    local raw="$1"
    if [[ "$raw" != *:* ]]; then
        printf '%s' "${raw,,}"
        return 0
    fi
    local v="${raw%%:*}"
    local d="${raw#*:}"
    printf '%s:%s' "$(normalize_hex_id "$v")" "$(normalize_hex_id "$d")"
}

read_sys_file() {
    local path="$1"
    if [[ -r "$path" ]]; then
        local val=""
        IFS= read -r val < "$path" || true
        if [[ -n "$val" ]]; then
            printf '%s' "$val"
            return 0
        fi
    fi
    printf 'INDISPONÍVEL'
}

resolve_basename() {
    local path="$1"
    local resolved=""
    if command -v readlink >/dev/null 2>&1; then
        resolved="$(readlink -f "$path" 2>/dev/null || true)"
    fi
    if [[ -n "$resolved" ]]; then
        printf '%s' "${resolved##*/}"
    else
        printf 'INDISPONÍVEL'
    fi
}

# --- Cabeçalho ---
echo "=== RDNA2_INVENTORY ==="
if command -v date >/dev/null 2>&1; then
    printf 'timestamp=%s\n' "$(date -Iseconds 2>/dev/null || echo 'INDISPONÍVEL')"
else
    printf 'timestamp=INDISPONÍVEL\n'
fi
if command -v uname >/dev/null 2>&1; then
    printf 'kernel=%s\n' "$(uname -r 2>/dev/null || echo 'INDISPONÍVEL')"
    printf 'arch=%s\n' "$(uname -m 2>/dev/null || echo 'INDISPONÍVEL')"
else
    printf 'kernel=INDISPONÍVEL\n'
    printf 'arch=INDISPONÍVEL\n'
fi

# --- 1. GPU / DRM / PCI / HWMON ---
echo ""
echo "=== GPU_PCI_DRM ==="

declare -a GPU_CARDS=()
declare -a GPU_PCIS=()
declare -a GPU_VDS=()
declare -a GPU_SUBSYS=()
declare -a GPU_DRIVERS=()
declare -a GPU_BOOTVGA=()
declare -a GPU_DEVPATHS=()

if [[ -d "$SYS_DRM" ]]; then
    shopt -s nullglob
    drm_entries=("$SYS_DRM"/card[0-9]*)
    shopt -u nullglob
    for card_path in "${drm_entries[@]}"; do
        card_name="${card_path##*/}"
        # Ignorar conectores (ex.: card1-DP-2)
        [[ "$card_name" == *-* ]] && continue
        [[ -d "$card_path" ]] || continue
        dev_path="$card_path/device"
        [[ -d "$dev_path" ]] || continue

        pci_slot="$(resolve_basename "$dev_path")"
        vendor_raw="$(read_sys_file "$dev_path/vendor")"
        device_raw="$(read_sys_file "$dev_path/device")"
        subsys_v_raw="$(read_sys_file "$dev_path/subsystem_vendor")"
        subsys_d_raw="$(read_sys_file "$dev_path/subsystem_device")"

        if [[ "$vendor_raw" != "INDISPONÍVEL" && "$device_raw" != "INDISPONÍVEL" ]]; then
            vd="$(normalize_hex_id "$vendor_raw"):$(normalize_hex_id "$device_raw")"
        else
            vd="INDISPONÍVEL"
        fi
        if [[ "$subsys_v_raw" != "INDISPONÍVEL" && "$subsys_d_raw" != "INDISPONÍVEL" ]]; then
            subsys="$(normalize_hex_id "$subsys_v_raw"):$(normalize_hex_id "$subsys_d_raw")"
        else
            subsys="INDISPONÍVEL"
        fi

        driver="INDISPONÍVEL"
        if [[ -e "$dev_path/driver" ]]; then
            driver="$(resolve_basename "$dev_path/driver")"
        fi
        boot_vga="$(read_sys_file "$dev_path/boot_vga")"

        GPU_CARDS+=("$card_name")
        GPU_PCIS+=("$pci_slot")
        GPU_VDS+=("$vd")
        GPU_SUBSYS+=("$subsys")
        GPU_DRIVERS+=("$driver")
        GPU_BOOTVGA+=("$boot_vga")
        GPU_DEVPATHS+=("$dev_path")
    done
fi

gpu_count="${#GPU_CARDS[@]}"
printf 'gpu_count=%d\n' "$gpu_count"

for ((i = 0; i < gpu_count; i++)); do
    printf 'gpu[%d]=card:%s pci:%s id:%s subsys:%s driver:%s boot_vga:%s\n' \
        "$i" "${GPU_CARDS[$i]}" "${GPU_PCIS[$i]}" "${GPU_VDS[$i]}" \
        "${GPU_SUBSYS[$i]}" "${GPU_DRIVERS[$i]}" "${GPU_BOOTVGA[$i]}"
done

# Seleção explícita ou única (nunca selecionar card1 implicitamente)
target_idx=-1
target_gpu_status="AUSENTE"
target_filter_vd=""
if [[ -n "$TARGET_VENDOR_DEVICE" ]]; then
    target_filter_vd="$(normalize_vendor_device "$TARGET_VENDOR_DEVICE")"
fi

if (( gpu_count == 0 )); then
    target_gpu_status="AUSENTE"
elif [[ -n "$TARGET_PCI" || -n "$target_filter_vd" ]]; then
    declare -a matched=()
    for ((i = 0; i < gpu_count; i++)); do
        ok=1
        if [[ -n "$TARGET_PCI" && "${GPU_PCIS[$i],,}" != "${TARGET_PCI,,}" ]]; then
            ok=0
        fi
        if [[ -n "$target_filter_vd" && "${GPU_VDS[$i],,}" != "${target_filter_vd,,}" ]]; then
            ok=0
        fi
        if (( ok == 1 )); then
            matched+=("$i")
        fi
    done
    if (( ${#matched[@]} == 1 )); then
        target_idx="${matched[0]}"
        target_gpu_status="SELECIONADO"
    elif (( ${#matched[@]} == 0 )); then
        target_gpu_status="NAO_ENCONTRADO"
    else
        target_gpu_status="AMBIGUO"
    fi
elif (( gpu_count == 1 )); then
    target_idx=0
    target_gpu_status="UNICO"
else
    target_gpu_status="AMBIGUO"
fi

printf 'target_gpu_status=%s\n' "$target_gpu_status"

if (( target_idx >= 0 )); then
    t_dev="${GPU_DEVPATHS[$target_idx]}"
    printf 'target_card=%s\n' "${GPU_CARDS[$target_idx]}"
    printf 'target_pci=%s\n' "${GPU_PCIS[$target_idx]}"
    printf 'target_vendor_device=%s\n' "${GPU_VDS[$target_idx]}"
    printf 'target_driver=%s\n' "${GPU_DRIVERS[$target_idx]}"
    printf 'target_vram_total_bytes=%s\n' "$(read_sys_file "$t_dev/mem_info_vram_total")"
    printf 'target_vram_used_bytes=%s\n' "$(read_sys_file "$t_dev/mem_info_vram_used")"
    printf 'target_gpu_busy_percent=%s\n' "$(read_sys_file "$t_dev/gpu_busy_percent")"
    printf 'target_dpm_perf_level=%s\n' "$(read_sys_file "$t_dev/power_dpm_force_performance_level")"

    hwmon_dir=""
    if [[ -d "$t_dev/hwmon" ]]; then
        shopt -s nullglob
        hwmons=("$t_dev/hwmon"/hwmon*)
        shopt -u nullglob
        if (( ${#hwmons[@]} > 0 )); then
            hwmon_dir="${hwmons[0]}"
        fi
    fi
    if [[ -n "$hwmon_dir" && -d "$hwmon_dir" ]]; then
        printf 'target_hwmon=%s\n' "${hwmon_dir##*/}"
        printf 'target_hwmon_name=%s\n' "$(read_sys_file "$hwmon_dir/name")"
        printf 'target_power1_average_uw=%s\n' "$(read_sys_file "$hwmon_dir/power1_average")"
        printf 'target_power1_cap_uw=%s\n' "$(read_sys_file "$hwmon_dir/power1_cap")"
        printf 'target_temp1_mc=%s\n' "$(read_sys_file "$hwmon_dir/temp1_input")"
        printf 'target_temp2_mc=%s\n' "$(read_sys_file "$hwmon_dir/temp2_input")"
    else
        printf 'target_hwmon=INDISPONÍVEL\n'
        printf 'target_hwmon_name=INDISPONÍVEL\n'
        printf 'target_power1_average_uw=INDISPONÍVEL\n'
        printf 'target_power1_cap_uw=INDISPONÍVEL\n'
        printf 'target_temp1_mc=INDISPONÍVEL\n'
        printf 'target_temp2_mc=INDISPONÍVEL\n'
    fi
else
    reason="$target_gpu_status"
    printf 'target_card=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_pci=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_vendor_device=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_driver=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_vram_total_bytes=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_vram_used_bytes=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_gpu_busy_percent=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_dpm_perf_level=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_hwmon=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_power1_average_uw=INDISPONÍVEL (%s)\n' "$reason"
    printf 'target_temp1_mc=INDISPONÍVEL (%s)\n' "$reason"
    if [[ "$target_gpu_status" == "AMBIGUO" ]]; then
        echo "target_hint=Use --pci <0000:bb:dd.f> ou --vendor-device <vvvv:dddd> para desambiguar."
    fi
fi

# --- 2. Mesa / Pacotes gráficos ---
echo ""
echo "=== MESA_PACKAGES ==="
if command -v pacman >/dev/null 2>&1; then
    for pkg in mesa vulkan-radeon lib32-vulkan-radeon vulkan-tools wine mangohud gamescope protontricks lact; do
        ver="$(pacman -Q "$pkg" 2>/dev/null | awk '{print $2}' || true)"
        printf 'pkg_%s=%s\n' "${pkg//-/_}" "${ver:-ausente}"
    done
else
    echo "pacman=INDISPONÍVEL"
fi

# --- 3. Vulkan ---
echo ""
echo "=== VULKAN ==="
if command -v vulkaninfo >/dev/null 2>&1; then
    vk_summary="$(vulkaninfo --summary 2>/dev/null || true)"
    if [[ -n "$vk_summary" ]]; then
        vk_inst="$(awk -F': ' '/Vulkan Instance Version:/ {print $2; exit}' <<< "$vk_summary")"
        printf 'vulkan_instance_version=%s\n' "${vk_inst:-INDISPONÍVEL}"
        vk_devs="$(grep -E '^\s*(GPU[0-9]+:|apiVersion|driverVersion|vendorID|deviceID|deviceType|deviceName|driverName|driverInfo)' <<< "$vk_summary" || true)"
        if [[ -n "$vk_devs" ]]; then
            printf '%s\n' "$vk_devs"
        else
            echo "vulkan_devices=INDISPONÍVEL"
        fi
    else
        echo "vulkan_summary=INDISPONÍVEL"
    fi

    # Match a single Vulkan block, never combine features across adapters.
    vk_full=""
    if (( target_idx >= 0 )); then
        id_count=0
        for vd in "${GPU_VDS[@]}"; do
            if [[ "$vd" == "${GPU_VDS[$target_idx]}" ]]; then
                id_count=$((id_count + 1))
            fi
        done
        if vk_raw="$(vulkaninfo 2>/dev/null)"; then
            vk_full="$(awk -v pci="${GPU_PCIS[$target_idx]}" -v vd="${GPU_VDS[$target_idx]}" -v copies="$id_count" '
                function hex(v) {
                    v=tolower(v); sub(/^0x/, "", v)
                    while (length(v) < 4) v="0" v
                    return v
                }
                function save(   addr) {
                    if (!active || vendor ":" device != vd) return
                    same++
                    if (domain=="" && bus=="" && slot=="" && fn=="") {
                        fallback=block
                        return
                    }
                    if (domain !~ /^[0-9]+$/ || bus !~ /^[0-9]+$/ ||
                        slot !~ /^[0-9]+$/ || fn !~ /^[0-9]+$/) return
                    addr=sprintf("%04x:%02x:%02x.%x",domain,bus,slot,fn)
                    if (addr==tolower(pci)) { matches++; chosen=block }
                }
                /^[[:space:]]*GPU[0-9]+:[[:space:]]*$/ {
                    save()
                    active=1
                    vendor=device=domain=bus=slot=fn=block=""
                    next
                }
                active {
                    if ($1=="vendorID") vendor=hex($3)
                    if ($1=="deviceID") device=hex($3)
                    if ($1=="pciDomain") domain=$3
                    if ($1=="pciBus") bus=$3
                    if ($1=="pciDevice") slot=$3
                    if ($1=="pciFunction") fn=$3
                    if ($1 ~ /^(subgroupSize|subgroupSizeControl|shaderIntegerDotProduct|integerDotProduct4x8BitPackedSignedAccelerated|VK_KHR_cooperative_matrix)$/)
                        block=block $0 "\n"
                }
                END {
                    save()
                    if (matches==1) printf "%s", chosen
                    else if (!matches && same==1 && copies==1) printf "%s", fallback
                }
            ' <<< "$vk_raw")"
        fi
    fi
    if [[ -n "$vk_full" ]]; then
        dot4_accel="$(awk -F'=' '/integerDotProduct4x8BitPackedSignedAccelerated/ {gsub(/[[:space:]]/, "", $2); print $2; exit}' <<< "$vk_full")"
        dot_feat="$(awk -F'=' '/shaderIntegerDotProduct[[:space:]]*=/ {gsub(/[[:space:]]/, "", $2); print $2; exit}' <<< "$vk_full")"
        sg_size="$(awk -F'=' '/subgroupSize[[:space:]]*=/ {gsub(/[[:space:]]/, "", $2); print $2; exit}' <<< "$vk_full")"
        sg_ctrl="$(awk -F'=' '/subgroupSizeControl[[:space:]]*=/ {gsub(/[[:space:]]/, "", $2); print $2; exit}' <<< "$vk_full")"
        if grep -q 'VK_KHR_cooperative_matrix' <<< "$vk_full"; then
            coopmat="true"
        else
            coopmat="false"
        fi
        printf 'vulkan_shaderIntegerDotProduct=%s\n' "${dot_feat:-INDISPONÍVEL}"
        printf 'vulkan_dot4_4x8_signed_accel=%s\n' "${dot4_accel:-INDISPONÍVEL}"
        printf 'vulkan_subgroupSize=%s\n' "${sg_size:-INDISPONÍVEL}"
        printf 'vulkan_subgroupSizeControl=%s\n' "${sg_ctrl:-INDISPONÍVEL}"
        printf 'vulkan_VK_KHR_cooperative_matrix=%s\n' "$coopmat"
    else
        echo "vulkan_features=INDISPONÍVEL"
    fi
else
    echo "vulkaninfo=INDISPONÍVEL"
fi

# --- 4. Proton e VKD3D ---
echo ""
echo "=== PROTON_VKD3D ==="
proton_found=0
IFS=':' read -r -a compat_arr <<< "$COMPAT_DIRS"
for base in "${compat_arr[@]}"; do
    [[ -n "$base" && -d "$base" ]] || continue
    shopt -s nullglob
    entries=("$base"/*)
    shopt -u nullglob
    for dir in "${entries[@]}"; do
        [[ -e "$dir" ]] || continue
        name="${dir##*/}"
        real="$dir"
        if command -v readlink >/dev/null 2>&1; then
            real="$(readlink -f "$dir" 2>/dev/null || printf '%s' "$dir")"
        fi
        ver="INDISPONÍVEL"
        if [[ -r "$real/version" ]]; then
            IFS= read -r ver < "$real/version" || true
            [[ -n "$ver" ]] || ver="INDISPONÍVEL"
        fi

        vkd3d_ver="INDISPONÍVEL"
        dll_cand=""
        for cand in \
            "$real/files/lib/wine/vkd3d-proton/x86_64-windows/d3d12core.dll" \
            "$real/files/lib64/wine/vkd3d-proton/d3d12core.dll" \
            "$real/files/lib/vkd3d/x86_64-windows/d3d12core.dll"; do
            if [[ -r "$cand" ]]; then
                dll_cand="$cand"
                break
            fi
        done
        if [[ -z "$dll_cand" ]] && command -v find >/dev/null 2>&1; then
            dll_cand="$(find "$real" -maxdepth 6 -name 'd3d12core.dll' 2>/dev/null | head -n 1 || true)"
        fi
        if [[ -n "$dll_cand" && -r "$dll_cand" ]]; then
            if command -v strings >/dev/null 2>&1; then
                vkd3d_ver="$(grep -m1 -E 'vkd3d-proton-[0-9a-zA-Z._+-]+|^[0-9]+\.[0-9]+(\.[0-9]+)?([+-][0-9a-zA-Z._-]+)?$' < <(strings "$dll_cand" 2>/dev/null) || true)"
                if [[ -z "$vkd3d_ver" ]]; then
                    vkd3d_ver="presente (versão não extraída)"
                fi
            else
                vkd3d_ver="presente (strings ausente)"
            fi
        fi

        printf 'proton[%d]=name:%s version:%s vkd3d:%s\n' "$proton_found" "$name" "$ver" "$vkd3d_ver"
        proton_found=$((proton_found + 1))
    done
done
printf 'proton_count=%d\n' "$proton_found"

# --- 5. Compositor e Monitor (sem serial e sem títulos de janelas) ---
echo ""
echo "=== COMPOSITOR_DISPLAY ==="
sess_type="${XDG_SESSION_TYPE:-INDISPONÍVEL}"
wl_disp="${WAYLAND_DISPLAY:-}"
xdg_rt="${XDG_RUNTIME_DIR:-}"
desktop="${XDG_CURRENT_DESKTOP:-INDISPONÍVEL}"
printf 'session_type=%s\n' "$sess_type"
printf 'desktop=%s\n' "$desktop"

wl_socket_ok=0
if [[ -n "$wl_disp" ]]; then
    if [[ "$wl_disp" == /* ]]; then
        [[ -S "$wl_disp" ]] && wl_socket_ok=1
    elif [[ -n "$xdg_rt" && -S "$xdg_rt/$wl_disp" ]]; then
        wl_socket_ok=1
    fi
fi

if (( wl_socket_ok == 1 )); then
    printf 'wayland_socket=DISPONÍVEL\n'
else
    printf 'wayland_socket=INDISPONÍVEL\n'
fi

if (( wl_socket_ok == 0 )); then
    echo "compositor_outputs=INDISPONÍVEL (sessão sem socket)"
elif command -v umbriel >/dev/null 2>&1; then
    umb_out="$(umbriel outputs 2>/dev/null || true)"
    if [[ -n "$umb_out" ]]; then
        # Filtrar estritamente: manter apenas conector, estado, modo atual/preferido, VRR, HDR, Direct scanout, escala/transformação.
        # Nunca imprimir descrição do monitor ou Config name (contêm número de série).
        printf '%s\n' "$umb_out" | awk '
            /^[^[:space:]]/ {
                print "output=" $1
                next
            }
            /^[[:space:]]*(Enabled|Power|Scale|Transform|Adaptive sync|HDR|Direct scanout):/ {
                sub(/^[[:space:]]+/, "  ")
                print
                next
            }
            /\(current\)/ || /\(preferred\)/ {
                sub(/^[[:space:]]+/, "  mode: ")
                print
                next
            }
        '
    else
        echo "compositor_outputs=INDISPONÍVEL (umbriel sem saída)"
    fi
else
    echo "compositor_outputs=INDISPONÍVEL (umbriel ausente)"
fi

# --- 6. Limites de FPS e estado de energia (somente leitura) ---
echo ""
echo "=== FPS_LIMITS_AND_POWER ==="
if [[ -r "$MANGOHUD_CONF" ]]; then
    # Retain only validated values, never free-form comments or env entries.
    mh_value() {
        awk -F= -v key="$1" -v allowed="$2" '
            { sub(/#.*/, ""); gsub(/^[[:space:]]+|[[:space:]]+$/, "") }
            NF==2 && $1==key { value=($2 ~ allowed ? $2 : "") }
            END { print value }
        ' "$MANGOHUD_CONF"
    }
    mh_fps="$(mh_value fps_limit '^[0-9]+(,[0-9]+)*$')"
    mh_method="$(mh_value fps_limit_method '^(early|late)$')"
    mh_vsync="$(mh_value vsync '^-?[0-9]+$')"
    printf 'mangohud_fps_limit=%s\n' "${mh_fps:-nao_definido}"
    printf 'mangohud_fps_limit_method=%s\n' "${mh_method:-nao_definido}"
    printf 'mangohud_vsync=%s\n' "${mh_vsync:-nao_definido}"
else
    echo "mangohud_conf=INDISPONÍVEL"
fi

if [[ -r "$CACHY_GAMES_CONF" ]]; then
    cg_global="$(awk '
        $1=="*" {
            rule=""
            for (i=2; i<=NF && $i !~ /^#/; ++i)
                if ($i ~ /^(fps=[0-9]+|fsr4=(on|off|auto|force))$/)
                    rule=rule (rule ? " " : "") $i
        }
        END { print rule }
    ' "$CACHY_GAMES_CONF")"
    printf 'cachy_game_global_rule=%s\n' "${cg_global:-nao_definido}"
else
    echo "cachy_game_conf=INDISPONÍVEL"
fi

printf 'cpu_governor=%s\n' "$(read_sys_file "$SYS_CPUFREQ")"
printf 'sched_ext_state=%s\n' "$(read_sys_file "$SYS_SCHED_EXT/state")"
printf 'sched_ext_ops=%s\n' "$(read_sys_file "$SYS_SCHED_EXT/root/ops")"

# --- 7. Ferramentas ---
echo ""
echo "=== TOOLS ==="
missing_tools=()
for cmd in git bash python3 g++ clang++ spirv-val spirv-dis glslangValidator vulkaninfo dxc renderdoccmd perf mangohud gamescope wine protontricks shellcheck actionlint gh pwsh msbuild; do
    if command -v "$cmd" >/dev/null 2>&1; then
        printf 'tool_%s=presente\n' "${cmd//+/p}"
    else
        printf 'tool_%s=ausente\n' "${cmd//+/p}"
        missing_tools+=("$cmd")
    fi
done
if (( ${#missing_tools[@]} > 0 )); then
    printf 'missing_tools=%s\n' "$(IFS=,; echo "${missing_tools[*]}")"
else
    echo "missing_tools=nenhuma"
fi

if (( REQUIRE_TARGET == 1 )) && [[ "$target_gpu_status" != "UNICO" && "$target_gpu_status" != "SELECIONADO" ]]; then
    exit 2
fi
exit 0
