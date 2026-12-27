// SPDX-License-Identifier: GPL-3.0-or-later
// Extracted from HostPresentWait.cpp. See that file for original credits.
#pragma once
#include "HostPresentWaitPolicy.h"
#include <Windows.h>
#include <atomic>

namespace Pacing::HostPresentWait
{
struct HighResWaitableTimer
{
	HANDLE handle = nullptr;
	HighResWaitableTimer() noexcept
	{
		using CreateWaitableTimerExWFn = HANDLE (WINAPI*)(void*, LPCWSTR, DWORD, DWORD);
		if (HMODULE k32 = GetModuleHandleW(L"kernel32.dll"))
		{
			if (auto fn = reinterpret_cast<CreateWaitableTimerExWFn>(GetProcAddress(k32, "CreateWaitableTimerExW")))
			{
				handle = fn(nullptr, nullptr, CREATE_WAITABLE_TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
				if (!handle)
					handle = fn(nullptr, nullptr, 0u, TIMER_ALL_ACCESS);
			}
		}
	}
	~HighResWaitableTimer()
	{
		if (handle)
			CloseHandle(handle);
	}
	HighResWaitableTimer(const HighResWaitableTimer&) = delete;
	HighResWaitableTimer& operator=(const HighResWaitableTimer&) = delete;
};

inline int64_t NsFromQpc(int64_t qpcDelta, int64_t freq) noexcept
{
	if (freq <= 0)
		return 0;
	return (qpcDelta / freq) * 1000000000LL + ((qpcDelta % freq) * 1000000000LL) / freq;
}

inline int64_t QpcFromNs(int64_t ns, int64_t freq) noexcept
{
	if (freq <= 0 || ns <= 0)
		return 0;
	return (ns / 1000000000LL) * freq + ((ns % 1000000000LL) * freq) / 1000000000LL;
}

inline int64_t NowQpc() noexcept
{
	LARGE_INTEGER now{};
	QueryPerformanceCounter(&now);
	return now.QuadPart;
}

template<class StateT>
void WaitUntilQpc(StateT& s, int64_t targetQpc, int64_t freq) noexcept
{
	int64_t now = NowQpc();
	if (now >= targetQpc)
		return;

	thread_local WakeMargin margin;
	const auto fixedNs = s.spinNs.load(std::memory_order_relaxed);
	const bool adaptive = fixedNs == 0;
	if (!adaptive) margin = {};
	const int64_t spinMarginQpc = QpcFromNs(adaptive ? margin.ns : fixedNs, freq);
	if ((targetQpc - now) > spinMarginQpc)
	{
		thread_local HighResWaitableTimer timer;
		if (timer.handle != nullptr)
		{
			const int64_t sleep100ns = NsFromQpc((targetQpc - now) - spinMarginQpc, freq) / 100;
			if (sleep100ns > 0)
			{
				LARGE_INTEGER due{};
				due.QuadPart = -sleep100ns;
				if (SetWaitableTimer(timer.handle, &due, 0, nullptr, nullptr, FALSE))
				{
					const auto status = WaitForSingleObject(timer.handle, INFINITE);
					now = NowQpc();
					if (adaptive && status == WAIT_OBJECT_0)
						margin.Observe(NsFromQpc(now - (targetQpc - spinMarginQpc), freq));
				}
			}
		}
	}

	while ((targetQpc - now) > spinMarginQpc)
	{
		// A failed timer must not yield in a tight loop for an entire frame.
		if (adaptive && targetQpc - now > QpcFromNs(2000000, freq))
			Sleep(1);
		else
			Sleep(0);
		now = NowQpc();
	}
	const int64_t spinStart = now;
	while (now < targetQpc)
	{
		YieldProcessor();
		now = NowQpc();
	}
	s.spinTotalNs.fetch_add(NsFromQpc(now - spinStart, freq), std::memory_order_relaxed);
	s.overshootNs.fetch_add(NsFromQpc(now - targetQpc, freq), std::memory_order_relaxed);
	s.waitCount.fetch_add(1, std::memory_order_relaxed);
}

}
