#pragma once
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Numeric RVA layout resolver for official Intel libxess_fg.dll / libxell.dll
// builds. Replaces the legacy Intel byte-witness table (RuntimeLayout.generated.h)
// with pure numeric RVAs keyed by module version + PE TimeDateStamp + SizeOfImage,
// plus structural verification of the decoder thunk and call site.

#include <Windows.h>
#include <algorithm>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <iterator>
#include <map>
#include <mutex>
#include <stdexcept>
#include <string>
#include <vector>

namespace xess_layout {

struct RvaEntry {
    uint32_t key;
    uint32_t rva;
};

struct Fields {
    uint32_t implementationChain{8};
    uint32_t chainQueue{0x28};
    uint32_t chainNative{0x30};
    uint32_t chainPresenter{0x120};
    uint32_t overrideCount{0x16c};
    uint8_t keep2xSkip{0x09};
};

inline constexpr Fields kFg78Fields{0x08, 0x28, 0x30, 0x120, 0x16c, 0x09};
inline constexpr Fields kFg95Fields{0x10, 0x28, 0x38, 0x128, 0x18c, 0x0c};

struct KnownBuild {
    const char* name;
    uint16_t major;
    uint16_t minor;
    uint16_t patch;
    uint16_t build;
    uint32_t timeDateStamp;
    uint32_t sizeOfImage;
    Fields fields;
    const RvaEntry* entries;
    size_t entryCount;
};

// Pure numeric RVAs for official Intel libxess_fg.dll 1.3.1.78 (no Intel code bytes).
inline constexpr RvaEntry kFg78Entries[] = {
    {0x15be920u, 0x15be920u}, // model table
    {0x01ad217u, 0x01ad217u}, // decode call site
    {0x0011230u, 0x0011230u}, // decode thunk
    {0x019fda0u, 0x019fda0u}, // decode function
    {0x01a09c0u, 0x01a09c0u}, // resize function
    {0x01a45c2u, 0x01a45c2u}, // override clamp site
    {0x01a517du, 0x01a517du}, // default ceiling site
    {0x020973bu, 0x020973bu}, // reported max site
    {0x021b86bu, 0x021b86bu}, // live count no-reinit site
};

// Pure numeric RVAs for official Intel libxess_fg.dll 1.3.4.95 (no Intel code bytes).
inline constexpr RvaEntry kFg95Entries[] = {
    {0x15be920u, 0x15a8920u}, // model table
    {0x01ad217u, 0x01aceceu}, // decode call site
    {0x0011230u, 0x0011460u}, // decode thunk
    {0x019fda0u, 0x01a0480u}, // decode function
    {0x01a09c0u, 0x01a10a0u}, // resize function
    {0x01a45c2u, 0x01a4e52u}, // override clamp site
    {0x01a517du, 0x01a5a1du}, // default ceiling site
    {0x020973bu, 0x020605bu}, // reported max site
    {0x021b86bu, 0x0218aebu}, // live count no-reinit site
};

inline constexpr KnownBuild kKnownFgBuilds[] = {
    {"fg78", 1, 3, 1, 78, 0x69cb0f4du, 0x15ed000u, kFg78Fields, kFg78Entries, std::size(kFg78Entries)},
    {"fg95", 1, 3, 4, 95, 0x6a95ed0fu, 0x15d7000u, kFg95Fields, kFg95Entries, std::size(kFg95Entries)},
};

// Pure numeric RVA for official Intel libxell.dll 1.x gated build.
inline constexpr RvaEntry kLl10Entries[] = {
    {0x000d1c9u, 0x000d1c9u}, // XeLL generated-frame gate
};

// Sentinel entry for ungated Intel libxell.dll SDK 2.1.x+ (no patch applied to libxell.dll).
inline constexpr RvaEntry kLlUngatedEntries[] = {
    {0x000d1b0u, 0x000d1b0u},
};

inline constexpr KnownBuild kKnownLlBuilds[] = {
    {"ll10", 1, 0, 0, 0, 0x6a561284u, 0x006a000u, Fields{}, kLl10Entries, std::size(kLl10Entries)},
};

// Kept for source compatibility with callers that register a host redirect filter.
using EntryRedirectFilter = bool (*)(const void* entry) noexcept;
inline std::atomic<EntryRedirectFilter> entryRedirectFilter{nullptr};

class Image {
    struct Section { uint32_t start, size, flags; };
    std::vector<Section> sections;
    uintptr_t base{};
    uint32_t bytes{};
    uint32_t stamp{};

public:
    explicit Image(HMODULE module) : base(reinterpret_cast<uintptr_t>(module)) {
        IMAGE_DOS_HEADER dos{};
        if (!Read(0, &dos, sizeof(dos)) || dos.e_magic != IMAGE_DOS_SIGNATURE
            || dos.e_lfanew <= 0 || dos.e_lfanew > 0x1000)
            throw std::runtime_error("layout_dos_identity");
        IMAGE_NT_HEADERS64 nt{};
        if (!Read(dos.e_lfanew, &nt, sizeof(nt)) || nt.Signature != IMAGE_NT_SIGNATURE
            || nt.FileHeader.Machine != IMAGE_FILE_MACHINE_AMD64
            || nt.OptionalHeader.Magic != IMAGE_NT_OPTIONAL_HDR64_MAGIC
            || nt.FileHeader.SizeOfOptionalHeader != sizeof(IMAGE_OPTIONAL_HEADER64)
            || !nt.FileHeader.NumberOfSections
            || nt.FileHeader.NumberOfSections > 96
            || nt.OptionalHeader.SizeOfImage > 0x20000000u)
            throw std::runtime_error("layout_pe_identity");
        bytes = nt.OptionalHeader.SizeOfImage;
        stamp = nt.FileHeader.TimeDateStamp;
        if (bytes < 0x10000u) throw std::runtime_error("layout_image_bounds");
        const uint32_t table = uint32_t(dos.e_lfanew) + sizeof(nt);
        for (unsigned i = 0; i < nt.FileHeader.NumberOfSections; ++i) {
            IMAGE_SECTION_HEADER section{};
            if (!Read(table + i * sizeof(section), &section, sizeof(section))
                || section.VirtualAddress >= bytes
                || section.Misc.VirtualSize > bytes - section.VirtualAddress)
                throw std::runtime_error("layout_section_bounds");
            for (const auto& old : sections) {
                if (section.VirtualAddress < old.start + old.size
                    && old.start < section.VirtualAddress + section.Misc.VirtualSize)
                    throw std::runtime_error("layout_section_overlap");
            }
            sections.push_back({section.VirtualAddress, section.Misc.VirtualSize, section.Characteristics});
        }
    }

    uint32_t SizeOfImage() const noexcept { return bytes; }
    uint32_t TimeDateStamp() const noexcept { return stamp; }

    bool Read(uint32_t rva, void* output, size_t count) const noexcept {
        if (!base || !count || count > 0x400000u || (bytes && (rva >= bytes || count > bytes - rva)))
            return false;
        uintptr_t p = base + rva, end = p + count;
        if (end < p) return false;
        for (auto next = p; next < end;) {
            MEMORY_BASIC_INFORMATION m{};
            if (VirtualQuery(reinterpret_cast<void*>(next), &m, sizeof(m)) != sizeof(m)
                || m.AllocationBase != reinterpret_cast<void*>(base)
                || m.Type != MEM_IMAGE || m.State != MEM_COMMIT
                || (m.Protect & (PAGE_GUARD | PAGE_NOACCESS)))
                return false;
            const auto limit = reinterpret_cast<uintptr_t>(m.BaseAddress) + m.RegionSize;
            if (limit <= next) return false;
            next = std::min(limit, end);
        }
        SIZE_T got{};
        return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<void*>(p), output, count, &got)
            && got == count;
    }

    bool Range(uint32_t rva, size_t count, unsigned kind) const noexcept {
        for (const auto& s : sections) {
            if (rva < s.start || rva - s.start >= s.size || count > s.size - (rva - s.start)) continue;
            return kind == 0 ? true
                : kind == 1 ? (s.flags & IMAGE_SCN_MEM_EXECUTE) != 0
                : kind == 2 ? (s.flags & IMAGE_SCN_MEM_WRITE) != 0 && !(s.flags & IMAGE_SCN_MEM_EXECUTE)
                : !(s.flags & (IMAGE_SCN_MEM_WRITE | IMAGE_SCN_MEM_EXECUTE)) && (s.flags & IMAGE_SCN_MEM_READ);
        }
        return false;
    }

    uint32_t Rel32Target(uint32_t site, uint32_t dispOffset, uint32_t instrEnd, unsigned kind) const {
        int32_t displacement{};
        if (!Read(site + dispOffset, &displacement, 4)) throw std::runtime_error("layout_edge_read");
        const int64_t target = int64_t(site) + instrEnd + displacement;
        if (target <= 0 || target >= bytes || !Range(uint32_t(target), 1, kind))
            throw std::runtime_error("layout_edge_owner");
        return uint32_t(target);
    }
};

struct Layout {
    const char* family{};
    Fields fields{};
    std::map<uint32_t, uint32_t> addresses;

    uint32_t Rva(uint32_t reference) const {
        const auto found = addresses.find(reference);
        if (found == addresses.end()) throw std::runtime_error("layout_address_unmapped");
        return found->second;
    }
};

inline Layout Discover(HMODULE module, bool fg) {
    const Image image(module);
    const auto versionFn = GetProcAddress(module, fg ? "xefgSwapChainGetVersion" : "xellGetVersion");
    const auto address = reinterpret_cast<uintptr_t>(versionFn);
    const auto base = reinterpret_cast<uintptr_t>(module);
    struct Version { uint16_t major, minor, patch, build; } value{};
    if (!versionFn || address < base || address - base > UINT32_MAX
        || !image.Range(uint32_t(address - base), 5, 1)
        || reinterpret_cast<int(__cdecl*)(Version*)>(versionFn)(&value) != 0)
        throw std::runtime_error(fg ? "fg_feature_identity" : "ll_feature_identity");

    if (fg) {
        if (value.major != 1) throw std::runtime_error("fg_feature_identity");
        for (const auto& known : kKnownFgBuilds) {
            if (image.TimeDateStamp() != known.timeDateStamp
                || image.SizeOfImage() != known.sizeOfImage
                || value.major != known.major || value.minor != known.minor
                || value.patch != known.patch || value.build != known.build)
                continue;

            Layout result{known.name, known.fields, {}};
            for (size_t i = 0; i < known.entryCount; ++i) {
                const auto& e = known.entries[i];
                const unsigned kind = (e.key == 0x15be920u) ? 0u : 1u;
                if (!image.Range(e.rva, 1, kind))
                    throw std::runtime_error("layout_rva_out_of_range");
                result.addresses.emplace(e.key, e.rva);
            }

            // Structural check: decoder thunk jumps to decode, and decode call site calls thunk.
            const uint32_t decodeThunk = result.Rva(0x0011230u);
            unsigned char opcode{};
            if (!image.Read(decodeThunk, &opcode, 1) || opcode != 0xe9u
                || image.Rel32Target(decodeThunk, 1, 5, 1) != result.Rva(0x019fda0u))
                throw std::runtime_error("layout_decoder_target");

            const uint32_t callSite = result.Rva(0x01ad217u);
            if (!image.Read(callSite, &opcode, 1) || opcode != 0xe8u
                || image.Rel32Target(callSite, 1, 5, 1) != decodeThunk)
                throw std::runtime_error("layout_callsite_target");

            return result;
        }
    } else {
        for (const auto& known : kKnownLlBuilds) {
            if (image.TimeDateStamp() != known.timeDateStamp
                || image.SizeOfImage() != known.sizeOfImage)
                continue;
            Layout result{known.name, known.fields, {}};
            for (size_t i = 0; i < known.entryCount; ++i) {
                if (!image.Range(known.entries[i].rva, 1, 1))
                    throw std::runtime_error("layout_rva_out_of_range");
                result.addresses.emplace(known.entries[i].key, known.entries[i].rva);
            }
            return result;
        }
        // SDK 2.1.x+ libxell.dll is ungated (supports up to 6x without patching libxell.dll).
        if (value.major >= 2) {
            Layout result{"llu21x", Fields{}, {}};
            for (const auto& e : kLlUngatedEntries) result.addresses.emplace(e.key, e.rva);
            return result;
        }
    }

    char detail[160]{};
    std::snprintf(detail, sizeof(detail), "%s (ver=%u.%u.%u.%u ts=0x%08x img=0x%x)",
                  fg ? "fg_layout_not_supported" : "ll_layout_not_supported",
                  value.major, value.minor, value.patch, value.build,
                  image.TimeDateStamp(), image.SizeOfImage());
    throw std::runtime_error(detail);
}

inline const Layout& Get(HMODULE module, bool fg = true) {
    static std::mutex mutex;
    static std::map<std::pair<HMODULE, bool>, Layout> cache;
    std::lock_guard lock(mutex);
    const auto key = std::make_pair(module, fg);
    if (const auto it = cache.find(key); it != cache.end()) return it->second;
    auto layout = Discover(module, fg);
    HMODULE pinned{};
    if (!GetModuleHandleExW(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_PIN,
        reinterpret_cast<LPCWSTR>(module), &pinned) || pinned != module)
        throw std::runtime_error("layout_module_pin");
    return cache.emplace(key, std::move(layout)).first->second;
}

inline uint32_t Rva(HMODULE module, uint32_t reference, bool fg = true) {
    return Get(module, fg).Rva(reference);
}

inline bool Pair(HMODULE fg, HMODULE ll) noexcept {
    try { Get(fg); Get(ll, false); return true; } catch (...) { return false; }
}

} // namespace xess_layout
