// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include "veyra/engine/AdaptiveFgMultiplier.h"
#include <algorithm>
#include <cmath>
#include <cstdint>

namespace veyra::engine {

// Per-gap frame generation decision for live streams (VEYRA_FG_PER_GAP=1).
//
// After duplicate removal (ContentDedup), real frames arrive a whole number of
// display refreshes apart. A 60 FPS game at 60 Hz has 1-refresh gaps (16.67 ms)
// and passes through at 1X with zero scheduling hold while keeping DLSS history
// seeded. When a frame slips to 2 refreshes (33.3 ms), or on a 30 FPS game,
// the pair is filled with 2X (or up to `ceiling` on higher refresh rates).
//
// Long stalls (`gap > maxGap`, e.g. loading hitches or network hiccups) pass
// through at 1X with zero scheduling hold so we never waste GPU/latency trying
// to generate an already-expired interpolated frame across a stutter.
struct PerGapFgDecision {
    unsigned multiplier = 2;          // 2..ceiling when generating; 2 with passThrough=true for 1X
    int64_t nominal100ns = 0;         // game's normal beat in 100ns units (whole refreshes, held 0.5 s)
    int64_t pairSpan100ns = 0;        // gap span for generated pairs (>0 only when !passThrough)
    int64_t maxGap100ns = 0;          // hitch threshold in 100ns units
    bool passThrough = false;         // true -> show B directly at 1X (zero scheduling hold, reseed DLSS)
    bool hitch = false;               // true -> gap exceeded maxGap100ns
};

inline PerGapFgDecision evaluatePerGapFg(
    FrameGenerationBackend backend,
    unsigned ceiling,
    double targetFps,
    double contentFps,
    int64_t gap100ns,
    int64_t now100ns,
    AdaptiveFgGate& nominalGate,
    int64_t maxGapOverride100ns = 0)
{
    PerGapFgDecision out;
    if (!std::isfinite(targetFps) || targetFps <= 0.01) {
        return out;
    }

    const double period = 1e7 / targetFps;
    // Beat in whole refreshes: 1 for a 60 FPS game at 60 Hz, 2 for 30 FPS.
    // Unknown while duplicate removal is still measuring: assume 2.
    const unsigned beat = (std::isfinite(contentFps) && contentFps > 0.01)
        ? unsigned(std::clamp<long long>(std::llround(targetFps / contentFps), 1, 4))
        : 2u;
    const unsigned held = nominalGate.update(beat, now100ns);
    out.nominal100ns = int64_t(std::llround(period * double(held)));
    out.maxGap100ns = maxGapOverride100ns > 0
        ? maxGapOverride100ns
        : out.nominal100ns + int64_t(std::llround(period)) + 50000;

    if (gap100ns > 0 && gap100ns <= out.maxGap100ns) {
        const auto slots = std::llround(double(gap100ns) / period);
        if (slots <= 1) {
            out.passThrough = true;
            out.multiplier = 2;
        } else {
            out.pairSpan100ns = gap100ns;
            unsigned chosen = unsigned(std::clamp<long long>(slots, 2, (long long)ceiling));
            while (chosen > 2 && !displayFgMultiplierSelectable(backend, chosen)) --chosen;
            out.multiplier = chosen;
        }
    } else if (gap100ns > out.maxGap100ns) {
        // Long hitch / stutter: pass real frame B through immediately instead of
        // generating an expired frame across a huge scene discontinuity.
        out.hitch = true;
        out.passThrough = true;
        out.multiplier = 2;
    } else {
        // Unknown or zero gap (e.g. very first packet): pass through cleanly.
        out.passThrough = true;
        out.multiplier = 2;
    }

    return out;
}

} // namespace veyra::engine
