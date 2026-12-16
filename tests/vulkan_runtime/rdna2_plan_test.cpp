// SPDX-License-Identifier: GPL-3.0-or-later
#include "Timing/AbPolicy.h"
#include <cassert>
#include <fstream>
#include <iostream>
int main() {
    using namespace xefg_ab;
    std::ifstream f("../../tools/rdna2-ab.txt");
    auto config = ParseAbConfig(std::string(std::istreambuf_iterator<char>(f), {}));
    assert(config.valid && config.parseErrors == 0 && config.hotSets.size()==3);
    assert(config.hotSets.back().w64Mask==0x1ffffu);
    auto csv=FormatAbSummaryCsv({{"w64",{1.0},{1.0},true,false,0u},{"w32",{1.0},{1.0},false,true,0u}});
    assert(csv.find(",unavailable")!=std::string::npos && csv.find(",partial")!=std::string::npos);
    unsigned cases = 0;
    for (bool ab : {false,true}) for (bool native : {false,true})
    for (unsigned r=0;r<=4;++r) for (unsigned layer=0;layer<=33;++layer)
    for (unsigned mask : {0u,1u,0x15555u,0x1ffffu}) {
        auto route = static_cast<AbRoute>(r);
        auto p = PlanExtraPsos(ab,route,mask,native,0xaaaa);
        assert(p.hotDot4 == (native && ab && r==1));
        auto effective = ab ? route : AbRoute::Hybrid;
        auto target = ResolveLayerVariant(effective,layer,0,ab?mask:0xaaaa,true,true);
        assert(p.needsWave64(layer) == (target == HybridLayerVariant::W64));
        ++cases;
    }
    std::cout << cases << " PSO cases OK\n";
}
