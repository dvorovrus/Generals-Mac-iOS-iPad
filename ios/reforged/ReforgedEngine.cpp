/*
 * Engine entry based on Reforged Main/PosixMain.cpp at 2b331b2.
 * Copyright 2025 Electronic Arts Inc., 2026 Ilyas Akın.
 * SPDX-License-Identifier: GPL-3.0-or-later
 */
#include "PreRTS.h"

#include "ReforgedEngine.h"
#include "Lib/BaseType.h"
#include "Platform/RenderTypes.h"
#include "Common/CriticalSection.h"
#include "Common/Debug.h"
#include "Common/EarlyOptions.h"
#include "Common/GameEngine.h"
#include "Common/GameMemory.h"
#include "Common/version.h"
#include "SdlDevice/Common/SdlGameEngine.h"
#include "PosixDevice/Common/PosixInstallRoot.h"
#include "BuildVersion.h"
#include "GeneratedVersion.h"
#include "posixpath.h"

#include <SDL3/SDL.h>
#include <cstdio>
#include <cstdlib>
#include <exception>
#include <filesystem>
#include <string>
#include <vector>
#include <fcntl.h>
#include <unistd.h>

// GeneralsX @feature Codex 29/11/2026 Supply executable-owned symbols inside the engine image.
const Char *g_strFile = "data\\Generals.str";
const Char *g_csfFile = "data\\%s\\Generals.csf";
static char s_noAppPrefix[] = "";
char *gAppPrefix = s_noAppPrefix;
RenderWindow ApplicationHWnd = NULL;
Bool ApplicationIsBorderless = FALSE;

GameEngine *CreateGameEngine()
{
    const SdlGameEngine::WindowRequest request = { FALSE, FALSE, FALSE, FALSE, FALSE };
    return NEW SdlGameEngine(request);
}

namespace
{
CriticalSection unicodeSection, dmaSection, memorySection, logSection;
bool engineUsed = false;

bool within(const std::filesystem::path &path, const std::filesystem::path &root)
{
    auto part = path.begin();
    for (auto prefix = root.begin(); prefix != root.end(); ++prefix, ++part)
        if (part == path.end() || *part != *prefix)
            return false;
    return true;
}

struct ScopedProcessState
{
    int directory = -1;
    bool restoreState = false;
    bool overlaySet = false;
    bool touchHintSet = false;
    const bool rootWasReadOnly = PosixPath_Root_Read_Only();
    const bool hadState = std::getenv("ZH_USER_DATA_DIR") != nullptr;
    const std::string state = hadState ? std::getenv("ZH_USER_DATA_DIR") : "";
    const char *const oldHint = SDL_GetHint(SDL_HINT_TOUCH_MOUSE_EVENTS);
    const bool hadHint = oldHint != nullptr;
    const std::string hint = hadHint ? oldHint : "";

    ~ScopedProcessState()
    {
        if (overlaySet)
        {
            PosixPath_Set_Overlays({});
            PosixPath_Set_Root_Read_Only(rootWasReadOnly);
        }
        if (directory >= 0)
        {
            if (fchdir(directory) != 0)
                std::perror("Reforged: restore working directory");
            close(directory);
        }
        if (restoreState)
        {
            const int result = hadState ? setenv("ZH_USER_DATA_DIR", state.c_str(), 1)
                                        : unsetenv("ZH_USER_DATA_DIR");
            if (result != 0)
                std::perror("Reforged: restore state environment");
        }
        if (touchHintSet)
        {
            if (hadHint)
                SDL_SetHint(SDL_HINT_TOUCH_MOUSE_EVENTS, hint.c_str());
            else
                SDL_ResetHint(SDL_HINT_TOUCH_MOUSE_EVENTS);
        }
    }
};
}

// GeneralsX @feature Codex 29/11/2026 Enter the real game without a second UIApplicationMain.
extern "C" int GXReforgedRunEngineV1(const char *retailRoot, const char *overlayRoot,
                                    const char *stateRoot, char *report, size_t reportSize)
{
    if (!report || !reportSize)
        return GX_REFORGED_ENGINE_INVALID_INPUT;
    if (!SDL_IsMainThread())
    {
        std::snprintf(report, reportSize, "Reforged requires the UIKit main thread.");
        return GX_REFORGED_ENGINE_INVALID_INPUT;
    }
    if (engineUsed)
    {
        std::snprintf(report, reportSize, "Reforged engine can only run once per process.");
        return GX_REFORGED_ENGINE_ALREADY_USED;
    }
    if (!retailRoot || retailRoot[0] != '/' || !overlayRoot || overlayRoot[0] != '/' ||
        !stateRoot || stateRoot[0] != '/')
    {
        std::snprintf(report, reportSize, "Reforged requires absolute retail, overlay and state directories.");
        return GX_REFORGED_ENGINE_INVALID_INPUT;
    }

    try
    {
        const auto retail = std::filesystem::canonical(retailRoot);
        const auto overlay = std::filesystem::canonical(overlayRoot);
        const auto state = std::filesystem::weakly_canonical(stateRoot);
        if (within(state, retail) || within(retail, state) || within(state, overlay) ||
            within(overlay, state) || within(retail, overlay) || within(overlay, retail) ||
            !std::filesystem::is_directory(overlay))
        {
            std::snprintf(report, reportSize, "Reforged requires three separate directories.");
            return GX_REFORGED_ENGINE_INVALID_INPUT;
        }
        const PosixInstallCheck check = PosixCheckInstallFolder(retail.string(), { overlay.string() });
        if (check != INSTALL_OK)
        {
            const std::string reason = PosixInstallCheckMessage(check, retail.string());
            std::snprintf(report, reportSize, "%s", reason.c_str());
            return GX_REFORGED_ENGINE_INVALID_INPUT;
        }

        ScopedProcessState process;
        process.directory = open(".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (process.directory < 0 || chdir(retail.c_str()) != 0 ||
            setenv("ZH_USER_DATA_DIR", state.c_str(), 1) != 0)
        {
            std::snprintf(report, reportSize, "Reforged could not configure the retail or state root.");
            return GX_REFORGED_ENGINE_START_FAILED;
        }
        process.restoreState = true;
        // EarlyOptions caches the state path. Consume the one allowed start before using it.
        engineUsed = true;
        char stateDirectory[4096];
        if (!findUserDataDirectory(stateDirectory, sizeof(stateDirectory)))
        {
            std::snprintf(report, reportSize, "Reforged could not initialize its writable state directory.");
            return GX_REFORGED_ENGINE_START_FAILED;
        }

        PosixPath_Set_Overlays({ overlay.string() });
        process.overlaySet = true;
        PosixPath_Set_Root_Read_Only(true);
        process.touchHintSet = SDL_SetHint(SDL_HINT_TOUCH_MOUSE_EVENTS, "1");

        GameSpeed_markMainStarted();
        TheUnicodeStringCriticalSection = &unicodeSection;
        TheDmaCriticalSection = &dmaSection;
        TheMemoryPoolCriticalSection = &memorySection;
        TheDebugLogCriticalSection = &logSection;
        initMemoryManager();
        DEBUG_INIT(DEBUG_FLAGS_DEFAULT);
        TheVersion = NEW Version;
        TheVersion->setVersion(VERSION_MAJOR, VERSION_MINOR, VERSION_BUILDNUM, VERSION_LOCALBUILDNUM,
            AsciiString(VERSION_BUILDUSER), AsciiString(VERSION_BUILDLOC),
            AsciiString(__TIME__), AsciiString(__DATE__));

        char gameName[] = "Reforged";
        char *arguments[] = { gameName, nullptr };
        std::fprintf(stderr, "[REFORGED] entering GameMain\n");
        GameMain(1, arguments);
        std::fprintf(stderr, "[REFORGED] GameMain returned\n");
        SdlGameEngine_releaseWindow();
        delete TheVersion;
        TheVersion = NULL;
        shutdownMemoryManager();
        DEBUG_SHUTDOWN();
        std::snprintf(report, reportSize, "Reforged game loop exited.");
        return GX_REFORGED_ENGINE_EXITED;
    }
    catch (const std::exception &error)
    {
        std::snprintf(report, reportSize, "Reforged setup failed: %s", error.what());
    }
    catch (...)
    {
        std::snprintf(report, reportSize, "Reforged stopped with incomplete engine state.");
    }
    return GX_REFORGED_ENGINE_START_FAILED;
}
