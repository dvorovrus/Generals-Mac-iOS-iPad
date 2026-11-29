#include "ReforgedHubRuntime.h"

#include "PosixDevice/Common/PosixInstallRoot.h"
#include <SDL3/SDL.h>

#include <cstdio>

namespace
{
// GeneralsX @feature Codex 29/11/2026 Report the upstream layout result separately
// so a missing archive or a filesystem exception cannot mask the graphics result.
const char *RetailLayout(const char *retailRoot, const char *bundleRoot)
{
    if (!retailRoot || !bundleRoot)
        return "unavailable";
    try
    {
        switch (PosixCheckInstallFolder(retailRoot, {bundleRoot}))
        {
            case INSTALL_OK: return "recognized";
            case INSTALL_NOT_A_FOLDER: return "folder missing or inaccessible";
            case INSTALL_NO_ZERO_HOUR: return "missing Zero Hour INIZH.big";
            case INSTALL_NO_BASE_GAME: return "missing base Generals Textures.big";
            case INSTALL_INSIDE_THE_APP: return "data root is inside the app bundle";
        }
    }
    catch (...)
    {
        return "filesystem check failed";
    }
    return "unknown layout result";
}
}

// GeneralsX @bugfix Codex 29/11/2026 Check SDL Metal and the retail layout without
// starting the Reforged engine. The result covers a Metal command buffer submission.
extern "C" int GXReforgedProbeV1(const char *retailRoot, const char *bundleRoot,
                                 char *report, size_t reportSize)
{
    if (!report || reportSize == 0)
        return 0;
    if (!SDL_IsMainThread() || SDL_GetVersion() != SDL_VERSION)
    {
        std::snprintf(report, reportSize, "Reforged requires UIKit's main thread and its matching shared SDL build.");
        return 0;
    }

    const char *layout = RetailLayout(retailRoot, bundleRoot);
    if (!SDL_InitSubSystem(SDL_INIT_VIDEO))
    {
        std::snprintf(report, reportSize, "Reforged SDL video initialization failed: %s. Retail layout: %s.",
                      SDL_GetError(), layout);
        return 0;
    }

    SDL_GPUDevice *device = SDL_CreateGPUDevice(SDL_GPU_SHADERFORMAT_MSL, false, "metal");
    SDL_GPUCommandBuffer *commands = device ? SDL_AcquireGPUCommandBuffer(device) : nullptr;
    const bool submitted = commands && SDL_SubmitGPUCommandBuffer(commands);
    const bool ready = submitted && SDL_WaitForGPUIdle(device);
    if (ready)
        std::snprintf(report, reportSize, "Reforged Metal probe passed. Retail layout: %s.", layout);
    else
        std::snprintf(report, reportSize, "Reforged Metal probe failed: %s. Retail layout: %s.",
                      SDL_GetError(), layout);

    if (device)
        SDL_DestroyGPUDevice(device);
    SDL_QuitSubSystem(SDL_INIT_VIDEO);
    return ready;
}
