#include "ReforgedHubRuntime.h"

#include "PosixDevice/Common/PosixInstallRoot.h"
#include <SDL3/SDL.h>

#include <cstdio>

// GeneralsX @feature Codex 28/11/2026 Exercise Reforged's shared SDL Metal path
// and retail validator with UIKit already running. Gameplay remains gated.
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

    try
    {
        const bool retailReady = retailRoot && bundleRoot &&
            PosixCheckInstallFolder(retailRoot, {bundleRoot}) == INSTALL_OK;
        if (!SDL_InitSubSystem(SDL_INIT_VIDEO))
        {
            std::snprintf(report, reportSize, "Reforged SDL video initialization failed: %s", SDL_GetError());
            return 0;
        }

        SDL_GPUDevice *device = SDL_CreateGPUDevice(SDL_GPU_SHADERFORMAT_MSL, false, "metal");
        SDL_GPUCommandBuffer *commands = device ? SDL_AcquireGPUCommandBuffer(device) : nullptr;
        const bool submitted = commands && SDL_SubmitGPUCommandBuffer(commands);
        const bool ready = submitted && SDL_WaitForGPUIdle(device);
        if (ready)
        {
            std::snprintf(report, reportSize, "Reforged Metal probe passed. Retail layout: %s.",
                          retailReady ? "recognized" : "place authorized retail files in Documents/ReforgedRetail");
        }
        else
        {
            std::snprintf(report, reportSize, "Reforged Metal probe failed: %s", SDL_GetError());
        }

        if (device)
            SDL_DestroyGPUDevice(device);
        SDL_QuitSubSystem(SDL_INIT_VIDEO);
        return ready;
    }
    catch (...)
    {
        std::snprintf(report, reportSize, "Reforged retail preflight failed.");
        return 0;
    }
}
