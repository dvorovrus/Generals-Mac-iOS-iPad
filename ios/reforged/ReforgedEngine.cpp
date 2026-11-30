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
// ReforgedEngine and gameengine must agree on RELEASE_DEBUG_LOGGING.
// Without it, DEBUG_INIT is a no-op and GameMain raises a modal dialog.
#if !defined(RELEASE_DEBUG_LOGGING) && !defined(_DEBUG) && !defined(_INTERNAL)
#error ReforgedEngine requires RELEASE_DEBUG_LOGGING in a Release Hub build
#endif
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
#include <ctime>
#include <cstring>
#include <string>
#include <vector>
#include <fcntl.h>
#include <limits.h>
#include <sys/stat.h>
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

// A jetsam kill (or native SIGABRT) cannot call any in-process crash handler.
// The persisted run marker and the SDL heartbeat survive the next Hub launch.
void recordReforgedRun(const char *state, const char *phase)
{
    if (!state || state[0] != '/')
        return;
    char path[PATH_MAX];
    const int count = std::snprintf(path, sizeof(path), "%s/ReforgedRunStatus.txt", state);
    if (count <= 0 || (size_t)count >= sizeof(path))
        return;
    FILE *file = std::fopen(path, "w");
    if (!file)
    {
        std::fprintf(stderr, "[REFORGED-DIAG] cannot save %s run marker\n", phase);
        return;
    }
    std::fprintf(file, "phase=%s\nunixSeconds=%lld\n", phase,
                 (long long)std::time(nullptr));
    std::fclose(file);
    std::fprintf(stderr, "[REFORGED-DIAG] run phase=%s\n", phase);
}

// Avoid the std::filesystem::path temporary allocated by one C++ runtime and
// deleted by another inside the already-running Game Hub (iPad SIGABRT +272).
// POSIX realpath/stat also provide symlink-safe canonical directory validation.
bool canonicalDirectory(const char *source, char (&resolved)[PATH_MAX])
{
    if (!source || !realpath(source, resolved))
        return false;
    struct stat info = {};
    return stat(resolved, &info) == 0 && S_ISDIR(info.st_mode);
}

bool within(const char *path, const char *root)
{
    const size_t length = std::strlen(root);
    return std::strncmp(path, root, length) == 0 &&
        (path[length] == '\0' || path[length] == '/' || (length == 1 && root[0] == '/'));
}

struct ScopedProcessState
{
    int directory = -1;
    bool restoreState = false;
    bool overlaySet = false;
    bool touchHintSet = false;
    const bool rootWasReadOnly = PosixPath_Root_Read_Only();
    // Snapshot process settings with libc allocation. std::string temporaries
    // can trigger mixed-allocator destruction before engine initialization.
    const char *const oldState = std::getenv("ZH_USER_DATA_DIR");
    const bool hadState = oldState != nullptr;
    char *const state = oldState ? strdup(oldState) : nullptr;
    const char *const oldHint = SDL_GetHint(SDL_HINT_TOUCH_MOUSE_EVENTS);
    const bool hadHint = oldHint != nullptr;
    char *const hint = oldHint ? strdup(oldHint) : nullptr;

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
            const int result = hadState && state ? setenv("ZH_USER_DATA_DIR", state, 1)
                                                 : unsetenv("ZH_USER_DATA_DIR");
            if (result != 0)
                std::perror("Reforged: restore state environment");
        }
        if (touchHintSet)
        {
            if (hadHint && hint)
                SDL_SetHint(SDL_HINT_TOUCH_MOUSE_EVENTS, hint);
            else
                SDL_ResetHint(SDL_HINT_TOUCH_MOUSE_EVENTS);
        }
        std::free(state);
        std::free(hint);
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

    bool gameEntered = false;
    char markerState[PATH_MAX] = {};
    try
    {
        char retail[PATH_MAX] = {};
        char overlay[PATH_MAX] = {};
        char state[PATH_MAX] = {};
        if (!canonicalDirectory(retailRoot, retail) || !canonicalDirectory(overlayRoot, overlay) ||
            !canonicalDirectory(stateRoot, state))
        {
            std::snprintf(report, reportSize, "Reforged needs accessible retail, overlay and state directories.");
            return GX_REFORGED_ENGINE_INVALID_INPUT;
        }
        if (within(state, retail) || within(retail, state) || within(state, overlay) ||
            within(overlay, state) || within(retail, overlay) || within(overlay, retail))
        {
            std::snprintf(report, reportSize, "Reforged requires three separate directories.");
            return GX_REFORGED_ENGINE_INVALID_INPUT;
        }
        std::fprintf(stderr, "[REFORGED] POSIX directories validated; checking retail install\n");
        const PosixInstallCheck check = PosixCheckInstallFolder(retail, { overlay });
        if (check != INSTALL_OK)
        {
            const std::string reason = PosixInstallCheckMessage(check, retail);
            std::snprintf(report, reportSize, "%s", reason.c_str());
            return GX_REFORGED_ENGINE_INVALID_INPUT;
        }
        std::fprintf(stderr, "[REFORGED] retail install validated; preparing process state\n");

        ScopedProcessState process;
        if ((process.hadState && !process.state) || (process.hadHint && !process.hint))
        {
            std::snprintf(report, reportSize, "Reforged could not snapshot process settings.");
            return GX_REFORGED_ENGINE_START_FAILED;
        }
        process.directory = open(".", O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (process.directory < 0 || chdir(retail) != 0 ||
            setenv("ZH_USER_DATA_DIR", state, 1) != 0)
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

        std::fprintf(stderr, "[REFORGED] state configured; mounting Reforged data\n");
        PosixPath_Set_Overlays({ overlay });
        process.overlaySet = true;
        PosixPath_Set_Root_Read_Only(true);
        // Hand all touch gestures to the Hub-only Reforged SDL adapter.
        // SDL automatic touch->mouse produces only clicks and conflicts with
        // our 2-finger pan/pinch translation.
        process.touchHintSet = SDL_SetHint(SDL_HINT_TOUCH_MOUSE_EVENTS, "0");

        GameSpeed_markMainStarted();
        TheUnicodeStringCriticalSection = &unicodeSection;
        TheDmaCriticalSection = &dmaSection;
        TheMemoryPoolCriticalSection = &memorySection;
        TheDebugLogCriticalSection = &logSection;
        initMemoryManager();
        DEBUG_INIT(DEBUG_FLAGS_DEFAULT);
        if (DebugGetFlags() == 0)
        {
            std::fprintf(stderr, "[REFORGED] ERROR: DebugInit did not initialize logger\n");
            std::snprintf(report, reportSize, "Reforged debug logging initialization failed.");
            return GX_REFORGED_ENGINE_START_FAILED;
        }
        std::fprintf(stderr, "[REFORGED] debug logging initialized (flags=%d)\n", DebugGetFlags());
        TheVersion = NEW Version;
        TheVersion->setVersion(VERSION_MAJOR, VERSION_MINOR, VERSION_BUILDNUM, VERSION_LOCALBUILDNUM,
            AsciiString(VERSION_BUILDUSER), AsciiString(VERSION_BUILDLOC),
            AsciiString(__TIME__), AsciiString(__DATE__));

        char gameName[] = "Reforged";
        char *arguments[] = { gameName, nullptr };
        strlcpy(markerState, state, sizeof(markerState));
        recordReforgedRun(markerState, "running");
        gameEntered = true;
        std::fprintf(stderr, "[REFORGED] entering GameMain\n");
        GameMain(1, arguments);
        recordReforgedRun(markerState, "exited");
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
        if (gameEntered)
            recordReforgedRun(markerState, "exception");
        std::snprintf(report, reportSize, "Reforged setup failed: %s", error.what());
    }
    catch (...)
    {
        if (gameEntered)
            recordReforgedRun(markerState, "exception");
        std::snprintf(report, reportSize, "Reforged stopped with incomplete engine state.");
    }
    return GX_REFORGED_ENGINE_START_FAILED;
}
