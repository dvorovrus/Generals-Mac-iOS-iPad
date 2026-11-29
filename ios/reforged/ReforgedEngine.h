#pragma once

#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

// GeneralsX @feature Codex 29/11/2026 Development-only, single-use engine entry.
// The caller owns SDL's UIKit bootstrap and must call on its main thread, before
// any other engine starts. Paths are absolute, borrowed for the duration of the
// call. This API is for a dedicated test host with a clean retail install.
enum GXReforgedEngineResultV1
{
    GX_REFORGED_ENGINE_EXITED = 0,
    GX_REFORGED_ENGINE_INVALID_INPUT = 1,
    GX_REFORGED_ENGINE_START_FAILED = 2,
    GX_REFORGED_ENGINE_ALREADY_USED = 3
};

typedef int (*GXReforgedRunEngineFunctionV1)(const char *retailRoot, const char *overlayRoot,
                                            const char *stateRoot, char *report, size_t reportSize);
int GXReforgedRunEngineV1(const char *retailRoot, const char *overlayRoot,
                        const char *stateRoot, char *report, size_t reportSize);

#ifdef __cplusplus
}
#endif
