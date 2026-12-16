#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Suíte de testes com fixtures para tools/rdna2-inventory.sh.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
SCRIPT="$REPO_ROOT/tools/rdna2-inventory.sh"

TMP_ROOT="$(mktemp -d)"
trap 'rm -rf "$TMP_ROOT"' EXIT

PASS=0
FAIL=0

assert_contains() {
    local output="$1"
    local needle="$2"
    local label="$3"
    if grep -Fq -- "$needle" <<< "$output"; then
        PASS=$((PASS + 1))
    else
        printf 'FAIL [%s]: esperado conter "%s"\n' "$label" "$needle" >&2
        FAIL=$((FAIL + 1))
    fi
}

assert_not_contains() {
    local output="$1"
    local needle="$2"
    local label="$3"
    if grep -Fq -- "$needle" <<< "$output"; then
        printf 'FAIL [%s]: não deveria conter "%s"\n' "$label" "$needle" >&2
        FAIL=$((FAIL + 1))
    else
        PASS=$((PASS + 1))
    fi
}

assert_eq() {
    local actual="$1"
    local expected="$2"
    local label="$3"
    if [[ "$actual" == "$expected" ]]; then
        PASS=$((PASS + 1))
    else
        printf 'FAIL [%s]: esperado "%s", obtido "%s"\n' "$label" "$expected" "$actual" >&2
        FAIL=$((FAIL + 1))
    fi
}

# Helper: cria uma GPU sintética em sysfs com symlink PCI real
make_gpu_fixture() {
    local root="$1"
    local card="$2"
    local pci="$3"
    local vendor="$4"
    local device="$5"
    local driver_name="$6"
    local hwmon_name="$7"
    local power_uw="$8"
    local vram_total="$9"

    mkdir -p "$root/drm" "$root/pci/$pci/hwmon/$hwmon_name" "$root/drivers/$driver_name"
    printf '%s\n' "$vendor" > "$root/pci/$pci/vendor"
    printf '%s\n' "$device" > "$root/pci/$pci/device"
    printf '0x1eae\n' > "$root/pci/$pci/subsystem_vendor"
    printf '0x6950\n' > "$root/pci/$pci/subsystem_device"
    printf '1\n' > "$root/pci/$pci/boot_vga"
    printf '%s\n' "$vram_total" > "$root/pci/$pci/mem_info_vram_total"
    printf '104857600\n' > "$root/pci/$pci/mem_info_vram_used"
    printf '12\n' > "$root/pci/$pci/gpu_busy_percent"
    printf 'auto\n' > "$root/pci/$pci/power_dpm_force_performance_level"
    printf '%s\n' "$driver_name" > "$root/pci/$pci/hwmon/$hwmon_name/name"
    printf '%s\n' "$power_uw" > "$root/pci/$pci/hwmon/$hwmon_name/power1_average"
    printf '303000000\n' > "$root/pci/$pci/hwmon/$hwmon_name/power1_cap"
    printf '41000\n' > "$root/pci/$pci/hwmon/$hwmon_name/temp1_input"
    printf '43000\n' > "$root/pci/$pci/hwmon/$hwmon_name/temp2_input"
    ln -s "$root/drivers/$driver_name" "$root/pci/$pci/driver"

    mkdir -p "$root/drm/$card" "$root/drm/${card}-DP-2"
    ln -s "$root/pci/$pci" "$root/drm/$card/device"
}

# Helper: cria um diretório de comandos mínimos (coreutils essenciais sem ferramentas opcionais)
make_minimal_path() {
    local bin_dir="$1"
    mkdir -p "$bin_dir"
    local cmd real_path
    for cmd in bash awk grep sed cut tail head cat date uname readlink find; do
        real_path="$(command -v "$cmd" 2>/dev/null || true)"
        if [[ -n "$real_path" ]]; then
            ln -sf "$real_path" "$bin_dir/$cmd"
        fi
    done
}

# --- Teste 1: Ausência de GPU + comandos ausentes + sessão sem socket ---
T1="$TMP_ROOT/t1"
mkdir -p "$T1/empty_drm" "$T1/bin"
make_minimal_path "$T1/bin"

set +e
out1="$(env -i PATH="$T1/bin" HOME="$T1/home" \
    RDNA2_INV_SYS_DRM="$T1/empty_drm" \
    RDNA2_INV_SYS_CPUFREQ="$T1/missing_gov" \
    RDNA2_INV_SYS_SCHED_EXT="$T1/missing_scx" \
    RDNA2_INV_COMPAT_DIRS="$T1/missing_compat" \
    RDNA2_INV_MANGOHUD_CONF="$T1/missing_mh" \
    RDNA2_INV_CACHY_GAMES_CONF="$T1/missing_cg" \
    bash "$SCRIPT" 2>&1)"
rc1=$?
set -e

assert_eq "$rc1" "0" "t1_exit_default"
assert_contains "$out1" "gpu_count=0" "t1_gpu_count_0"
assert_contains "$out1" "target_gpu_status=AUSENTE" "t1_target_ausente"
assert_contains "$out1" "target_pci=INDISPONÍVEL (AUSENTE)" "t1_pci_indisp"
assert_contains "$out1" "pacman=INDISPONÍVEL" "t1_pacman_indisp"
assert_contains "$out1" "vulkaninfo=INDISPONÍVEL" "t1_vulkaninfo_indisp"
assert_contains "$out1" "wayland_socket=INDISPONÍVEL" "t1_wayland_indisp"
assert_contains "$out1" "compositor_outputs=INDISPONÍVEL (sessão sem socket)" "t1_no_socket"
assert_contains "$out1" "mangohud_conf=INDISPONÍVEL" "t1_mh_indisp"
assert_contains "$out1" "cachy_game_conf=INDISPONÍVEL" "t1_cg_indisp"
assert_contains "$out1" "cpu_governor=INDISPONÍVEL" "t1_gov_indisp"
assert_contains "$out1" "tool_dxc=ausente" "t1_dxc_ausente"

set +e
env -i PATH="$T1/bin" HOME="$T1/home" \
    RDNA2_INV_SYS_DRM="$T1/empty_drm" \
    RDNA2_INV_COMPAT_DIRS="$T1/missing_compat" \
    bash "$SCRIPT" --require-target >/dev/null 2>&1
rc1_req=$?
set -e
assert_eq "$rc1_req" "2" "t1_require_target_fails_on_0_gpu"

# --- Teste 2: GPU única em card0 (garante que não pressupõe card1) ---
T2="$TMP_ROOT/t2"
mkdir -p "$T2/bin"
make_minimal_path "$T2/bin"
make_gpu_fixture "$T2" "card0" "0000:0c:00.0" "0x1002" "0x73a5" "amdgpu" "hwmon4" "18000000" "17163091968"

out2="$(env -i PATH="$T2/bin" HOME="$T2/home" \
    RDNA2_INV_SYS_DRM="$T2/drm" \
    RDNA2_INV_COMPAT_DIRS="$T2/missing_compat" \
    bash "$SCRIPT" --require-target)"
assert_contains "$out2" "gpu_count=1" "t2_gpu_count_1"
assert_contains "$out2" "target_gpu_status=UNICO" "t2_target_unico"
assert_contains "$out2" "target_card=card0" "t2_target_card0"
assert_contains "$out2" "target_pci=0000:0c:00.0" "t2_target_pci"
assert_contains "$out2" "target_hwmon=hwmon4" "t2_target_hwmon4"
assert_contains "$out2" "target_power1_average_uw=18000000" "t2_power"

# --- Teste 3: Múltiplas GPUs (card0 iGPU + card1 dGPU) — sem seleção implícita de card1 ---
T3="$TMP_ROOT/t3"
mkdir -p "$T3/bin"
make_minimal_path "$T3/bin"
make_gpu_fixture "$T3" "card0" "0000:00:02.0" "0x8086" "0xa780" "i915" "hwmon2" "7000000" "0"
make_gpu_fixture "$T3" "card1" "0000:03:00.0" "0x1002" "0x73a5" "amdgpu" "hwmon9" "21000000" "17163091968"

out3_amb="$(env -i PATH="$T3/bin" HOME="$T3/home" \
    RDNA2_INV_SYS_DRM="$T3/drm" \
    RDNA2_INV_COMPAT_DIRS="$T3/missing_compat" \
    bash "$SCRIPT")"
assert_contains "$out3_amb" "gpu_count=2" "t3_gpu_count_2"
assert_contains "$out3_amb" "target_gpu_status=AMBIGUO" "t3_ambiguous"
assert_contains "$out3_amb" "target_card=INDISPONÍVEL (AMBIGUO)" "t3_no_implicit_card1"
assert_not_contains "$out3_amb" "target_card=card1" "t3_not_card1"

set +e
env -i PATH="$T3/bin" HOME="$T3/home" \
    RDNA2_INV_SYS_DRM="$T3/drm" \
    RDNA2_INV_COMPAT_DIRS="$T3/missing_compat" \
    bash "$SCRIPT" --require-target >/dev/null 2>&1
rc3_req=$?
set -e
assert_eq "$rc3_req" "2" "t3_require_target_fails_on_ambiguous"

# Seleção explícita por --pci
out3_pci="$(env -i PATH="$T3/bin" HOME="$T3/home" \
    RDNA2_INV_SYS_DRM="$T3/drm" \
    RDNA2_INV_COMPAT_DIRS="$T3/missing_compat" \
    bash "$SCRIPT" --pci 0000:03:00.0 --require-target)"
assert_contains "$out3_pci" "target_gpu_status=SELECIONADO" "t3_pci_selected"
assert_contains "$out3_pci" "target_card=card1" "t3_pci_card1"
assert_contains "$out3_pci" "target_hwmon=hwmon9" "t3_pci_hwmon9"
assert_contains "$out3_pci" "target_power1_average_uw=21000000" "t3_pci_power_dgpu"
assert_not_contains "$out3_pci" "target_power1_average_uw=7000000" "t3_pci_no_igpu_mix"

# Seleção explícita por --vendor-device
out3_vd="$(env -i PATH="$T3/bin" HOME="$T3/home" \
    RDNA2_INV_SYS_DRM="$T3/drm" \
    RDNA2_INV_COMPAT_DIRS="$T3/missing_compat" \
    bash "$SCRIPT" --vendor-device 1002:73a5 --require-target)"
assert_contains "$out3_vd" "target_gpu_status=SELECIONADO" "t3_vd_selected"
assert_contains "$out3_vd" "target_pci=0000:03:00.0" "t3_vd_pci"

# PCI inexistente
set +e
out3_miss="$(env -i PATH="$T3/bin" HOME="$T3/home" \
    RDNA2_INV_SYS_DRM="$T3/drm" \
    RDNA2_INV_COMPAT_DIRS="$T3/missing_compat" \
    bash "$SCRIPT" --pci 0000:99:00.0 --require-target 2>&1)"
rc3_miss=$?
set -e
assert_eq "$rc3_miss" "2" "t3_missing_pci_exit_2"
assert_contains "$out3_miss" "target_gpu_status=NAO_ENCONTRADO" "t3_missing_pci_status"

# --- Teste 4: Duas GPUs idênticas (1002:73a5) — --vendor-device continua ambíguo ---
T4="$TMP_ROOT/t4"
mkdir -p "$T4/bin"
make_minimal_path "$T4/bin"
make_gpu_fixture "$T4" "card0" "0000:03:00.0" "0x1002" "0x73a5" "amdgpu" "hwmon8" "15000000" "17163091968"
make_gpu_fixture "$T4" "card1" "0000:08:00.0" "0x1002" "0x73a5" "amdgpu" "hwmon9" "25000000" "17163091968"

set +e
out4="$(env -i PATH="$T4/bin" HOME="$T4/home" \
    RDNA2_INV_SYS_DRM="$T4/drm" \
    RDNA2_INV_COMPAT_DIRS="$T4/missing_compat" \
    bash "$SCRIPT" --vendor-device 1002:73a5 --require-target 2>&1)"
rc4=$?
set -e
assert_eq "$rc4" "2" "t4_dup_vd_ambiguous_exit_2"
assert_contains "$out4" "target_gpu_status=AMBIGUO" "t4_dup_vd_ambiguous_status"

# --- Teste 5: Filtro de privacidade (sem serial do monitor nem UUIDs) + Proton/VKD3D + socket Wayland real ---
T5="$TMP_ROOT/t5"
mkdir -p "$T5/bin" "$T5/compat/Proton-Fake/files/lib/wine/vkd3d-proton/x86_64-windows" "$T5/rt"
make_minimal_path "$T5/bin"
make_gpu_fixture "$T5" "card1" "0000:03:00.0" "0x1002" "0x73a5" "amdgpu" "hwmon9" "14000000" "17163091968"

printf '1799999999 proton-fake-11.0\n' > "$T5/compat/Proton-Fake/version"
printf 'header\0vkd3d-proton-3.1.0-test\0footer\n' > "$T5/compat/Proton-Fake/files/lib/wine/vkd3d-proton/x86_64-windows/d3d12core.dll"
printf 'fps_limit=158 # /home/FICTICIO\nfps_limit_method=early\n' > "$T5/MangoHud.conf"
printf '* fps=158 fsr4=on env=TEST=/home/FICTICIO # fps=1\n' > "$T5/games.conf"

# Mock umbriel com serial falso que DEVE ser filtrado
cat > "$T5/bin/umbriel" <<'EOF'
#!/usr/bin/env bash
cat <<'OUT'
DP-2 "FAKEVENDOR MONITOR SECRET_SERIAL_999999 (DP-2)"
  Enabled: yes
  Power: on
  Config name: "FAKEVENDOR MONITOR SECRET_SERIAL_999999"
  Transform: normal
  Scale: 1.000000
  Adaptive sync: disabled
  HDR: off
  Direct scanout: inactive (composited)
  Modes:
    2560x1440 @ 164.958 Hz (current)
OUT
EOF
chmod +x "$T5/bin/umbriel"

# Mock vulkaninfo com UUID que DEVE ser filtrado
cat > "$T5/bin/vulkaninfo" <<'EOF'
#!/usr/bin/env bash
if [[ "${1:-}" == "--summary" ]]; then
cat <<'OUT'
Vulkan Instance Version: 1.4.363
GPU0:
	apiVersion         = 1.4.363
	driverVersion      = 26.3.2
	vendorID           = 0x1002
	deviceID           = 0x73a5
	deviceType         = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU
	deviceName         = AMD Radeon RX 6950 XT (RADV NAVI21)
	deviceUUID         = deadbeef-1111-2222-3333-444455556666
	driverName         = radv
	driverInfo         = Mesa 26.3.2-arch3.1
OUT
else
cat <<'OUT'
GPU0:
 vendorID = 0x1002
 deviceID = 0x73a5
	subgroupSize = 64
	subgroupSizeControl = true
	shaderIntegerDotProduct = true
	integerDotProduct4x8BitPackedSignedAccelerated = true
OUT
fi
EOF
chmod +x "$T5/bin/vulkaninfo"

# Cria um Unix domain socket real para testar detecção de wayland_socket=DISPONÍVEL
python3 -c '
import socket, sys, time
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.bind(sys.argv[1])
s.listen(1)
time.sleep(5)
' "$T5/rt/wayland-0" &
SOCK_PID=$!
# Aguarda criação do socket
for _ in 1 2 3 4 5 6 7 8 9 10; do
    [[ -S "$T5/rt/wayland-0" ]] && break
    sleep 0.1
done

strings_bin="$(command -v strings 2>/dev/null || true)"
if [[ -n "$strings_bin" ]]; then
    ln -sf "$strings_bin" "$T5/bin/strings"
fi

out5="$(env -i PATH="$T5/bin" HOME="$T5/home" \
    XDG_SESSION_TYPE=wayland \
    XDG_CURRENT_DESKTOP=umbriel \
    XDG_RUNTIME_DIR="$T5/rt" \
    WAYLAND_DISPLAY=wayland-0 \
    RDNA2_INV_SYS_DRM="$T5/drm" \
    RDNA2_INV_COMPAT_DIRS="$T5/compat" \
    RDNA2_INV_MANGOHUD_CONF="$T5/MangoHud.conf" \
    RDNA2_INV_CACHY_GAMES_CONF="$T5/games.conf" \
    bash "$SCRIPT" --require-target)"

kill "$SOCK_PID" 2>/dev/null || true
wait "$SOCK_PID" 2>/dev/null || true

assert_contains "$out5" "wayland_socket=DISPONÍVEL" "t5_socket_ok"
assert_contains "$out5" "output=DP-2" "t5_output_dp2"
assert_contains "$out5" "2560x1440 @ 164.958 Hz (current)" "t5_mode_current"
assert_not_contains "$out5" "SECRET_SERIAL_999999" "t5_no_serial_leak"
assert_not_contains "$out5" "deadbeef-1111" "t5_no_uuid_leak"
assert_contains "$out5" "proton[0]=name:Proton-Fake version:1799999999 proton-fake-11.0" "t5_proton_found"
assert_contains "$out5" "mangohud_fps_limit=158" "t5_mh_limit"
assert_contains "$out5" "cachy_game_global_rule=fps=158 fsr4=on" "t5_cg_rule"
assert_contains "$out5" "vulkan_dot4_4x8_signed_accel=true" "t5_dot4"
assert_contains "$out5" "vulkan_VK_KHR_cooperative_matrix=false" "t5_coopmat_false"

# --- Teste 6: WAYLAND_DISPLAY definido mas sem socket real (sessão órfã/headless) ---
out6="$(env -i PATH="$T5/bin" HOME="$T5/home" \
    XDG_SESSION_TYPE=wayland \
    XDG_CURRENT_DESKTOP=umbriel \
    XDG_RUNTIME_DIR="$T5/rt" \
    WAYLAND_DISPLAY=wayland-nao-existe \
    RDNA2_INV_SYS_DRM="$T5/drm" \
    RDNA2_INV_COMPAT_DIRS="$T5/missing_compat" \
    bash "$SCRIPT")"
assert_contains "$out6" "wayland_socket=INDISPONÍVEL" "t6_stale_env_no_socket"
assert_contains "$out6" "compositor_outputs=INDISPONÍVEL (sessão sem socket)" "t6_compositor_skipped"
assert_not_contains "$out6" "output=DP-2" "t6_umbriel_not_invoked"

assert_not_contains "$out5" "FICTICIO" "t5_no_path_leak"
assert_not_contains "$out5" "env=TEST" "t5_no_env_leak"

# Duas placas iguais, com a placa selecionada em segundo lugar.
cat > "$T4/bin/vulkaninfo" <<'MOCK'
#!/usr/bin/env bash
cat <<'DEVICES'
GPU0:
 vendorID = 0x1002
 deviceID = 0x73a5
 pciDomain = 0
 pciBus = 8
 pciDevice = 0
 pciFunction = 0
 subgroupSize = 32
 integerDotProduct4x8BitPackedSignedAccelerated = false
 VK_KHR_cooperative_matrix = 1
GPU1:
 vendorID = 0x1002
 deviceID = 0x73a5
 pciDomain = 0
 pciBus = 3
 pciDevice = 0
 pciFunction = 0
 subgroupSize = 64
 integerDotProduct4x8BitPackedSignedAccelerated = true
DEVICES
MOCK
chmod +x "$T4/bin/vulkaninfo"
probe_gpu() {
    env -i PATH="$T4/bin" HOME="$T4/home" RDNA2_INV_SYS_DRM="$T4/drm" bash "$SCRIPT" "$@"
}
out7="$(probe_gpu --pci 0000:03:00.0)"
assert_contains "$out7" "vulkan_dot4_4x8_signed_accel=true" "t7_second_dot4"
assert_contains "$out7" "vulkan_subgroupSize=64" "t7_second_subgroup"
assert_contains "$out7" "vulkan_VK_KHR_cooperative_matrix=false" "t7_second_matrix"
assert_contains "$(probe_gpu --pci 0000:08:00.0)" "vulkan_subgroupSize=32" "t7_first"
assert_contains "$(probe_gpu)" "vulkan_features=INDISPONÍVEL" "t7_ambiguous"
sed -i '/^ pci/d' "$T4/bin/vulkaninfo"
assert_contains "$(probe_gpu --pci 0000:03:00.0)" "vulkan_features=INDISPONÍVEL" "t7_no_pci"

printf 'rdna2_inventory_tests: %d passed, %d failed\n' "$PASS" "$FAIL"
(( FAIL == 0 ))
