// SPDX-License-Identifier: GPL-3.0-or-later
#include "Timing/DispatchTrace.h"
#include "pacing/HostPresentWaitPolicy.h"
#include <cassert>

int main()
{
	using namespace xefg_ab;
	TripletTrace trace;
	const TripletTrace::Sample full{0x1C238,0,0,0,true}, next{0x238,0,0,0,true};
	assert(!trace.Observe(42,2,next,false).observed);
	unsigned emitted = 0;
	for (int i=0; i<4096; ++i)
	{
		emitted += trace.Observe(42,1,full,i==0).emit;
		auto pair = trace.Observe(42,2,next,false);
		assert(pair.observed);
		emitted += pair.emit;
	}
	assert(emitted==2);
	for (auto bad : {TripletTrace::Sample{0x238,1,0,0,true}, {0x238,0,1,0,true},
		{0x238,0,0,1,true}, {0x238,0,0,0,false}, {0x38,0,0,0,true}})
	{
		trace.Observe(42,1,full,false);
		auto failure = trace.Observe(42,2,bad,false);
		assert(failure.emit && !failure.observed);
		trace.Observe(42,1,full,false);
		auto recovery = trace.Observe(42,2,next,false);
		assert(recovery.emit && recovery.observed);
	}
	trace.Observe(42,1,full,false);
	assert(!trace.Observe(43,2,next,false).observed);
	trace.Observe(43,1,next,false);
	assert(!trace.Observe(43,2,next,false).observed);
	trace.Observe(43,1,full,false);
	assert(trace.Observe(43,2,full,false).observed);
	assert(!trace.Observe(43,2,next,false).observed);
	using namespace Pacing;
	static_assert(AdaptiveHostSpin(true,L"auto") && !AdaptiveHostSpin(false,L"auto"));
	static_assert(!AdaptiveHostSpin(true,L"") && !AdaptiveHostSpin(true,L"250"));
	WakeMargin margin;
	margin.Observe(INT64_MAX);
	assert(margin.ns==400000);
	margin.Observe(0);
	assert(margin.ns==397500);
	for(int i=0;i<200;++i) margin.Observe(-100);
	assert(margin.ns==100000);
	margin.Observe(200000);
	assert(margin.ns==250000);
	std::puts("3x trace transitions, failures, wake margin: PASS");
}
