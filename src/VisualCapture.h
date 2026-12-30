#pragma once
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Opt-in, non-blocking, bounded asynchronous D3D12 visual capture for Round 10 Step A.2.
// - Strictly OFF by default (zero allocation, zero command recording, zero worker thread when unset).
// - Preserves original resource states, synchronization, and DeferredDestroy lifetime semantics.
// - Never blocks the GPU queue: when the readback ring is full, drops immediately and records drop counts.

#include "Log.h"
#include "Util.h"
#include "VisualCapturePolicy.h"

#include <Windows.h>
#include <d3d12.h>
#include <wrl/client.h>

#include <array>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

class VisualCapture
{
public:
	using Config = VisualCapturePolicy::Config;
	using CaptureMetadata = VisualCapturePolicy::CaptureMetadata;
	using FrameKind = VisualCapturePolicy::FrameKind;
	using HudStage = VisualCapturePolicy::HudStage;
	using DropReason = VisualCapturePolicy::DropReason;

	VisualCapture() = default;
	~VisualCapture() = default;

	VisualCapture(const VisualCapture&) = delete;
	VisualCapture& operator=(const VisualCapture&) = delete;

	static Config ReadConfigFromEnvironment() noexcept
	{
		Config cfg{};
		try
		{
			wchar_t flag[16]{};
			const DWORD flen = GetEnvironmentVariableW(L"XEFG_LAB_VISUAL_CAPTURE", flag, static_cast<DWORD>(std::size(flag)));
			if (flen == 0 || flen >= std::size(flag))
				return cfg;
			if (!(flag[0] == L'1' || _wcsicmp(flag, L"true") == 0 || _wcsicmp(flag, L"on") == 0))
				return cfg;

			wchar_t dirBuf[MAX_PATH * 2]{};
			const DWORD dlen = GetEnvironmentVariableW(L"XEFG_LAB_VISUAL_CAPTURE_DIR", dirBuf, static_cast<DWORD>(std::size(dirBuf)));
			if (dlen == 0 || dlen >= std::size(dirBuf))
				return cfg;
			cfg.outputDir = std::filesystem::path(dirBuf).string();
			cfg.enabled = true;

			auto readU32 = [](const wchar_t* name, uint32_t fallback) noexcept -> uint32_t {
				wchar_t b[32]{};
				const DWORD n = GetEnvironmentVariableW(name, b, static_cast<DWORD>(std::size(b)));
				if (n == 0 || n >= std::size(b))
					return fallback;
				wchar_t* end = nullptr;
				const unsigned long v = wcstoul(b, &end, 10);
				return (end && end != b) ? static_cast<uint32_t>(v) : fallback;
			};

			cfg.maxFrames = VisualCapturePolicy::ClampMaxFrames(readU32(L"XEFG_LAB_VISUAL_CAPTURE_MAX_FRAMES", VisualCapturePolicy::kDefaultMaxFrames));
			cfg.slotCount = VisualCapturePolicy::ClampSlots(readU32(L"XEFG_LAB_VISUAL_CAPTURE_SLOTS", VisualCapturePolicy::kDefaultSlots));
			cfg.pairGap = std::min(readU32(L"XEFG_LAB_VISUAL_CAPTURE_PAIR_GAP", 0u), 240u);
			cfg.skipRealFrames = readU32(L"XEFG_LAB_VISUAL_CAPTURE_SKIP", 0u);

			wchar_t inp[16]{};
			const DWORD ilen = GetEnvironmentVariableW(L"XEFG_LAB_VISUAL_CAPTURE_INPUTS", inp, static_cast<DWORD>(std::size(inp)));
			if (ilen > 0 && ilen < std::size(inp) && (inp[0] == L'0' || _wcsicmp(inp, L"false") == 0 || _wcsicmp(inp, L"off") == 0))
				cfg.captureInputs = false;

			wchar_t sc[128]{};
			const DWORD slen = GetEnvironmentVariableW(L"XEFG_LAB_VISUAL_CAPTURE_SCENE", sc, static_cast<DWORD>(std::size(sc)));
			if (slen > 0 && slen < std::size(sc))
				cfg.scene = std::filesystem::path(sc).string();
		}
		catch (...)
		{
			cfg.enabled = false;
		}
		return cfg;
	}

	void EnsureInitialized() noexcept
	{
		if (initAttempted_)
			return;
		initAttempted_ = true;
		cfg_ = ReadConfigFromEnvironment();
		if (!cfg_.enabled)
			return;

		try
		{
			outDir_ = std::filesystem::path(cfg_.outputDir);
			std::error_code ec;
			std::filesystem::create_directories(outDir_, ec);
			if (ec)
			{
				Log::Warn("visual_capture: failed to create output dir '{}' ({})", cfg_.outputDir, ec.message());
				cfg_.enabled = false;
				return;
			}
			manifestPath_ = outDir_ / L"capture_manifest.jsonl";
			summaryPath_ = outDir_ / L"capture_summary.json";
			startNs_ = NowMonotonicNs();
			ring_.Arm(cfg_);
			stopWorker_.store(false, std::memory_order_release);
			worker_ = std::thread(&VisualCapture::WorkerLoop, this);
			active_.store(true, std::memory_order_release);
			Log::Info("visual_capture: armed dir='{}' max_frames={} slots={} skip={} pair_gap={} inputs={} scene='{}'",
				cfg_.outputDir, cfg_.maxFrames, cfg_.slotCount, cfg_.skipRealFrames, cfg_.pairGap,
				cfg_.captureInputs ? 1 : 0, cfg_.scene);
		}
		catch (...)
		{
			cfg_.enabled = false;
			active_.store(false, std::memory_order_release);
		}
	}

	bool Enabled() const noexcept
	{
		return active_.load(std::memory_order_acquire);
	}

	bool CaptureInputsEnabled() const noexcept
	{
		return Enabled() && cfg_.captureInputs;
	}

	const std::string& Scene() const noexcept { return cfg_.scene; }

	bool BeginRealFrameWindow() noexcept
	{
		if (!Enabled())
			return false;
		std::lock_guard lock(mutex_);
		return ring_.BeginRealFrameWindow();
	}

	void Poll() noexcept
	{
		if (!Enabled())
			return;
		bool notify = false;
		{
			std::lock_guard lock(mutex_);
			const uint32_t promoted = ring_.PollReady([&](uint32_t idx) noexcept -> bool {
				const auto& s = slots_[idx];
				return s.signal && s.signal->IsGpuComplete();
			});
			notify = promoted > 0u;
		}
		if (notify)
			cv_.notify_one();
	}

	void RecordSkipEvent(const CaptureMetadata& meta) noexcept
	{
		if (!Enabled())
			return;
		try
		{
			std::lock_guard lock(mutex_);
			ring_.NoteSkipEvent();
			pendingJsonl_.push_back(ring_.FormatRecordJsonLine(meta));
		}
		catch (...)
		{
			return;
		}
		cv_.notify_one();
	}

	bool EnqueueReadback(ID3D12Device* device, ID3D12GraphicsCommandList* cmdList,
		ID3D12Resource* srcTex, D3D12_RESOURCE_STATES currentState,
		const CaptureMetadata& metaTemplate) noexcept
	{
		if (!Enabled() || !device || !cmdList || !srcTex)
			return false;

		const auto desc = srcTex->GetDesc();
		if (desc.Dimension != D3D12_RESOURCE_DIMENSION_TEXTURE2D || desc.SampleDesc.Count > 1u ||
			desc.Width == 0u || desc.Height == 0u)
		{
			std::lock_guard lock(mutex_);
			ring_.RecordDrop(DropReason::UnsupportedFormat);
			return false;
		}

		const uint32_t fmt = static_cast<uint32_t>(desc.Format);
		const uint32_t bpp = VisualCapturePolicy::BytesPerPixel(fmt);
		int32_t slotIdx = -1;
		uint64_t slotGen = 0u;
		{
			std::lock_guard lock(mutex_);
			slotIdx = ring_.TryAcquireSlot(fmt);
			if (slotIdx < 0)
				return false;
			slotGen = ring_.Generation();
		}

		D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint{};
		UINT numRows = 0u;
		UINT64 rowSizeBytes = 0u;
		UINT64 totalBytes = 0u;
		device->GetCopyableFootprints(&desc, 0u, 1u, 0u, &footprint, &numRows, &rowSizeBytes, &totalBytes);
		if (totalBytes == 0u || footprint.Footprint.RowPitch == 0u)
		{
			std::lock_guard lock(mutex_);
			ring_.AbortAcquire(slotIdx, DropReason::AllocFailed);
			return false;
		}

		Slot& slot = slots_[static_cast<uint32_t>(slotIdx)];
		if (!slot.buffer || slot.bufferBytes < totalBytes)
		{
			if (slot.buffer)
			{
				DeferredDestroy::Add(std::make_shared<Microsoft::WRL::ComPtr<ID3D12Resource>>(std::move(slot.buffer)),
					/*heavy=*/false);
				slot.bufferBytes = 0u;
			}
			D3D12_HEAP_PROPERTIES hp{};
			hp.Type = D3D12_HEAP_TYPE_READBACK;
			D3D12_RESOURCE_DESC rbDesc{};
			rbDesc.Dimension = D3D12_RESOURCE_DIMENSION_BUFFER;
			rbDesc.Width = totalBytes;
			rbDesc.Height = 1u;
			rbDesc.DepthOrArraySize = 1u;
			rbDesc.MipLevels = 1u;
			rbDesc.SampleDesc.Count = 1u;
			rbDesc.Layout = D3D12_TEXTURE_LAYOUT_ROW_MAJOR;
			if (FAILED(device->CreateCommittedResource(&hp, D3D12_HEAP_FLAG_NONE, &rbDesc,
				D3D12_RESOURCE_STATE_COPY_DEST, nullptr, IID_PPV_ARGS(&slot.buffer))) || !slot.buffer)
			{
				std::lock_guard lock(mutex_);
				ring_.AbortAcquire(slotIdx, DropReason::AllocFailed);
				return false;
			}
			slot.bufferBytes = totalBytes;
		}

		// Preserve final resource state unconditionally.
		if (currentState != D3D12_RESOURCE_STATE_COPY_SOURCE)
		{
			D3D12_RESOURCE_BARRIER pre{};
			pre.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
			pre.Transition.pResource = srcTex;
			pre.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
			pre.Transition.StateBefore = currentState;
			pre.Transition.StateAfter = D3D12_RESOURCE_STATE_COPY_SOURCE;
			cmdList->ResourceBarrier(1u, &pre);
		}

		D3D12_TEXTURE_COPY_LOCATION dst{};
		dst.pResource = slot.buffer.Get();
		dst.Type = D3D12_TEXTURE_COPY_TYPE_PLACED_FOOTPRINT;
		dst.PlacedFootprint = footprint;

		D3D12_TEXTURE_COPY_LOCATION src{};
		src.pResource = srcTex;
		src.Type = D3D12_TEXTURE_COPY_TYPE_SUBRESOURCE_INDEX;
		src.SubresourceIndex = 0u;

		cmdList->CopyTextureRegion(&dst, 0u, 0u, 0u, &src, nullptr);

		if (currentState != D3D12_RESOURCE_STATE_COPY_SOURCE)
		{
			D3D12_RESOURCE_BARRIER post{};
			post.Type = D3D12_RESOURCE_BARRIER_TYPE_TRANSITION;
			post.Transition.pResource = srcTex;
			post.Transition.Subresource = D3D12_RESOURCE_BARRIER_ALL_SUBRESOURCES;
			post.Transition.StateBefore = D3D12_RESOURCE_STATE_COPY_SOURCE;
			post.Transition.StateAfter = currentState;
			cmdList->ResourceBarrier(1u, &post);
		}

		CaptureMetadata meta = metaTemplate;
		meta.width = static_cast<uint32_t>(desc.Width);
		meta.height = desc.Height;
		meta.dxgiFormat = fmt;
		meta.rowPitch = footprint.Footprint.RowPitch;
		meta.bytesPerPixel = bpp;
		meta.colorspace = VisualCapturePolicy::ClassifyColorspace(fmt);
		meta.resourcePtr = reinterpret_cast<uint64_t>(srcTex);
		meta.cmdListPtr = reinterpret_cast<uint64_t>(cmdList);
		meta.cmdListType = CmdListTypeName(cmdList->GetType());
		meta.monotonicNs = NowMonotonicNs();
		meta.elapsedMs = (meta.monotonicNs >= startNs_) ? static_cast<double>(meta.monotonicNs - startNs_) * 1e-6 : 0.0;
		meta.scene = cfg_.scene;
		auto sig = DeferredDestroy::tActiveSignal;
		meta.signalRecordingId = sig ? sig->recordingId : 0u;

		char fname[192]{};
		std::snprintf(fname, sizeof(fname), "rf%05llu_ev%06llu_%s_i%u_p%u.raw",
			static_cast<unsigned long long>(meta.realFrameSeq),
			static_cast<unsigned long long>(meta.evalSeq),
			VisualCapturePolicy::FrameKindName(meta.frameKind),
			meta.frameIndex, meta.phase);
		meta.rawFile = fname;

		slot.meta = std::move(meta);
		slot.footprint = footprint;
		slot.numRows = numRows;
		slot.rowSizeBytes = rowSizeBytes;
		slot.signal = std::move(sig);
		slot.generation = slotGen;
		return true;
	}

	void OnResizeOrContextChange(const std::vector<std::shared_ptr<DeferredDestroy::FenceSignal>>& signals) noexcept
	{
		if (!Enabled())
			return;
		std::lock_guard lock(mutex_);
		const uint32_t dropped = ring_.OnResizeOrContextChange();
		if (dropped > 0u)
			Log::Info("visual_capture: resize/context change dropped {} in-flight slot(s)", dropped);
		for (uint32_t i = 0u; i < ring_.SlotCount(); ++i)
		{
			if (ring_.GetSlotState(i) == VisualCapturePolicy::SlotState::Free && slots_[i].buffer)
			{
				slots_[i].signal.reset();
				DeferredDestroy::Add(std::make_shared<Microsoft::WRL::ComPtr<ID3D12Resource>>(std::move(slots_[i].buffer)),
					/*heavy=*/false, signals);
				slots_[i].bufferBytes = 0u;
			}
		}
	}

	void Shutdown(const std::vector<std::shared_ptr<DeferredDestroy::FenceSignal>>& signals) noexcept
	{
		if (!initAttempted_)
			return;
		active_.store(false, std::memory_order_release);
		const bool terminating = Log::IsProcessShuttingDown();
		std::string summary;
		{
			std::lock_guard lock(mutex_);
			stopWorker_.store(true, std::memory_order_release);
			// Drain completed readbacks only. Never wait for an unsubmitted GPU fence.
			if (!terminating)
				ring_.PollReady([this](uint32_t i) noexcept {
					const auto& signal = slots_[i].signal;
					return signal && signal->IsGpuComplete();
				});
			else
				(void)ring_.OnShutdown();
		}
		cv_.notify_all();
		if (worker_.joinable())
		{
			if (!terminating)
				worker_.join();
			else
				worker_.detach();
		}
		{
			std::lock_guard lock(mutex_);
			if (!terminating)
				(void)ring_.OnShutdown();
			summary = ring_.FormatSummaryJson();
		}
		for (auto& s : slots_)
		{
			s.signal.reset();
			if (s.buffer)
			{
				DeferredDestroy::Add(std::make_shared<Microsoft::WRL::ComPtr<ID3D12Resource>>(std::move(s.buffer)),
					/*heavy=*/false, signals);
				s.bufferBytes = 0u;
			}
		}
		try
		{
			if (!summaryPath_.empty())
			{
				std::ofstream sf(summaryPath_, std::ios::binary | std::ios::trunc);
				if (sf.is_open())
					sf.write(summary.data(), static_cast<std::streamsize>(summary.size()));
			}
			Log::Info("visual_capture: shutdown summary={}", summary);
		}
		catch (...)
		{
		}
	}

	static uint64_t NowMonotonicNs() noexcept
	{
		return static_cast<uint64_t>(std::chrono::duration_cast<std::chrono::nanoseconds>(
			std::chrono::steady_clock::now().time_since_epoch()).count());
	}

	static const char* CmdListTypeName(D3D12_COMMAND_LIST_TYPE t) noexcept
	{
		switch (t)
		{
		case D3D12_COMMAND_LIST_TYPE_DIRECT:  return "DIRECT";
		case D3D12_COMMAND_LIST_TYPE_COMPUTE: return "COMPUTE";
		case D3D12_COMMAND_LIST_TYPE_COPY:    return "COPY";
		default:                              return "OTHER";
		}
	}

private:
	struct Slot
	{
		Microsoft::WRL::ComPtr<ID3D12Resource> buffer;
		UINT64 bufferBytes = 0u;
		D3D12_PLACED_SUBRESOURCE_FOOTPRINT footprint{};
		UINT numRows = 0u;
		UINT64 rowSizeBytes = 0u;
		std::shared_ptr<DeferredDestroy::FenceSignal> signal;
		CaptureMetadata meta{};
		uint64_t generation = 0u;
	};

	void WorkerLoop() noexcept
	{
#if defined(_WIN32) && !defined(XEFG_LINUX_SYNTAX_CHECK)
		SetThreadPriority(GetCurrentThread(), THREAD_PRIORITY_BELOW_NORMAL);
#endif
		std::ofstream manifest;
		for (;;)
		{
			int32_t readySlot = -1;
			std::vector<std::string> jsonlBatch;
			{
				std::unique_lock lock(mutex_);
				cv_.wait(lock, [&]() {
					if (stopWorker_.load(std::memory_order_acquire))
						return true;
					if (!pendingJsonl_.empty())
						return true;
					for (uint32_t i = 0u; i < ring_.SlotCount(); ++i)
					{
						if (ring_.GetSlotState(i) == VisualCapturePolicy::SlotState::ReadyToWrite)
							return true;
					}
					return false;
				});

				if (!pendingJsonl_.empty())
					jsonlBatch.swap(pendingJsonl_);
				readySlot = ring_.TakeNextReady();
				if (readySlot < 0 && jsonlBatch.empty() && stopWorker_.load(std::memory_order_acquire))
					break;
			}

			try
			{
				if (!manifest.is_open() && !manifestPath_.empty())
					manifest.open(manifestPath_, std::ios::binary | std::ios::out | std::ios::trunc);

				for (const auto& line : jsonlBatch)
				{
					if (manifest.is_open())
						manifest.write(line.data(), static_cast<std::streamsize>(line.size()));
				}
				if (readySlot >= 0)
				{
					Slot& slot = slots_[static_cast<uint32_t>(readySlot)];
					bool ok = false;
					if (slot.buffer && slot.numRows > 0u && slot.rowSizeBytes > 0u)
					{
						void* mapped = nullptr;
						D3D12_RANGE readRange{ 0u, static_cast<SIZE_T>(slot.bufferBytes) };
						if (SUCCEEDED(slot.buffer->Map(0u, &readRange, &mapped)) && mapped)
						{
							const auto fullPath = outDir_ / slot.meta.rawFile;
							std::ofstream rf(fullPath, std::ios::binary | std::ios::trunc);
							if (rf.is_open())
							{
								const auto* base = static_cast<const uint8_t*>(mapped) + slot.footprint.Offset;
								for (UINT r = 0u; r < slot.numRows; ++r)
								{
									rf.write(reinterpret_cast<const char*>(base + static_cast<size_t>(r) * slot.footprint.Footprint.RowPitch),
										static_cast<std::streamsize>(slot.rowSizeBytes));
								}
								rf.flush();
								rf.close();
								ok = static_cast<bool>(rf);
							}
							D3D12_RANGE writeRange{ 0u, 0u };
							slot.buffer->Unmap(0u, &writeRange);
						}
					}
					if (ok)
					{
						// Snapshot counters under the producer lock, never hold it over file I/O.
						const auto snapshot = [this] {
							std::lock_guard lock(mutex_);
							return ring_;
						}();
						const std::string line = snapshot.FormatRecordJsonLine(slot.meta);
						manifest.write(line.data(), static_cast<std::streamsize>(line.size()));
						manifest.flush();
						ok = static_cast<bool>(manifest);
					}
					slot.signal.reset();
					std::lock_guard lock(mutex_);
					ring_.ReleaseSlot(static_cast<uint32_t>(readySlot), ok);
				}
				if (readySlot < 0 && manifest.is_open())
					manifest.flush();
			}
			catch (...)
			{
				if (readySlot >= 0)
				{
					std::lock_guard lock(mutex_);
					ring_.ReleaseSlot(static_cast<uint32_t>(readySlot), false);
				}
			}
		}
	}

	bool initAttempted_ = false;
	std::atomic<bool> active_{ false };
	std::atomic<bool> stopWorker_{ false };
	Config cfg_{};
	std::filesystem::path outDir_;
	std::filesystem::path manifestPath_;
	std::filesystem::path summaryPath_;
	uint64_t startNs_ = 0u;

	std::mutex mutex_;
	std::condition_variable cv_;
	VisualCapturePolicy::RingController ring_{};
	std::array<Slot, VisualCapturePolicy::kMaxSlots> slots_{};
	std::vector<std::string> pendingJsonl_;
	std::thread worker_;
};
