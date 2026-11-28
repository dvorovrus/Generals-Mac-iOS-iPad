#pragma once

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

// GeneralsX @feature Codex 28/11/2026 Versioned C ABI with caller-owned storage.
// Call on the UIKit main thread before either game engine starts. All strings
// are borrowed for this call. The return value reports Metal probe success.
typedef int (*GXReforgedProbeFunctionV1)(const char *retailRoot, const char *bundleRoot,
                                        char *report, size_t reportSize);
int GXReforgedProbeV1(const char *retailRoot, const char *bundleRoot,
                      char *report, size_t reportSize);

#ifdef __cplusplus
}
#endif
