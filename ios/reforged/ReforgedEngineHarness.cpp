/*
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "ReforgedEngine.h"

#include <SDL3/SDL.h>
#include <SDL3/SDL_main.h>
#include <cstdio>
#include <cstdlib>
#include <dlfcn.h>
#include <filesystem>
#include <string>

// GeneralsX @feature Codex 29/11/2026 Exercise the engine image in a dedicated UIKit host.
int main(int, char **)
{
    const char *home = std::getenv("HOME");
    const char *bundle = SDL_GetBasePath();
    if (!home || home[0] != '/' || !bundle || bundle[0] != '/')
    {
        std::fprintf(stderr, "Reforged: could not locate the app container or bundle.\n");
        return 1;
    }

    const std::string retail = std::string(home) + "/Documents/GameData";
    const std::string state = std::string(home) + "/Library/Application Support/Reforged Engine Harness";
    const std::string overlay = std::string(bundle) + "/Overlay";
    const std::string enginePath = std::string(bundle) + "/Frameworks/ReforgedEngine.framework/ReforgedEngine";
    // GeneralsX @bugfix Codex 29/11/2026 Prepare the state directory for first launch, as the Hub does.
    std::error_code stateError;
    std::filesystem::create_directories(state, stateError);
    if (stateError)
    {
        std::fprintf(stderr, "Reforged: could not create the harness state directory: %s\n",
                     stateError.message().c_str());
        return GX_REFORGED_ENGINE_START_FAILED;
    }
    char report[1024] = {};
    // Keep the image loaded through process exit. Engine statics and callbacks may outlive GameMain.
    void *engine = dlopen(enginePath.c_str(), RTLD_NOW | RTLD_LOCAL | RTLD_FIRST);
    int result = GX_REFORGED_ENGINE_START_FAILED;
    if (engine)
    {
        auto run = reinterpret_cast<GXReforgedRunEngineFunctionV1>(dlsym(engine, "GXReforgedRunEngineV1"));
        if (run)
            result = run(retail.c_str(), overlay.c_str(), state.c_str(), report, sizeof(report));
        else
            std::snprintf(report, sizeof(report), "Reforged V1 engine entry is unavailable.");
    }
    else
    {
        const char *details = dlerror();
        std::snprintf(report, sizeof(report), "Reforged engine load failed: %s", details ? details : "unknown error");
    }
    if (result != GX_REFORGED_ENGINE_EXITED)
    {
        std::fprintf(stderr, "Reforged: %s\n", report);
        if (SDL_InitSubSystem(SDL_INIT_VIDEO))
        {
            SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Reforged Engine Harness", report, nullptr);
            SDL_QuitSubSystem(SDL_INIT_VIDEO);
        }
    }
    return result;
}
