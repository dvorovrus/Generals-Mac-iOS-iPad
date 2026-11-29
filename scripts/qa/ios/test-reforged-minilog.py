"""Compile and exercise the patched MiniLog with host filesystem and engine stubs."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def test_minilog(upstream, compiler):
    engine = upstream / "GeneralsMD/Code/GameEngine"
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        headers = {
            "PreRTS.h": """#include <cstdio>
#include <cstddef>
using Int = int;
#define _MAX_PATH 1024
#define FALSE false
struct AsciiString {
    char path[_MAX_PATH];
    void format(const char *fmt, const char *dir, const char *name) {
        std::snprintf(path, sizeof(path), fmt, dir, name);
    }
    const char *str() const { return path; }
};
""",
            "Lib/BaseType.h": "",
            "GameLogic/GameLogic.h": """struct GameLogic { int getFrame() const { return 42; } };
extern GameLogic *TheGameLogic;
""",
            "Common/ExecutableDirectory.h": """void getLogDirectory(char *, size_t, bool);
void getExecutableDirectory(char *, size_t, bool);
""",
            "zhio.h": "FILE *zh_fopen(const char *, const char *);\n",
        }
        for name, contents in headers.items():
            header = work / name
            header.parent.mkdir(parents=True, exist_ok=True)
            header.write_text(contents, encoding="utf-8")

        driver = work / "main.cpp"
        driver.write_text(r"""
#include "PreRTS.h"
#include "Common/MiniLog.h"
#include <cassert>
#include <cstring>

GameLogic *TheGameLogic;
static int directoryCalls;
static int openCalls;
static FILE *file;
static LogClass logger("Perf.txt");

void getLogDirectory(char *path, size_t size, bool)
{
    ++directoryCalls;
    std::snprintf(path, size, "logs");
}

void getExecutableDirectory(char *path, size_t size, bool trailing)
{
    getLogDirectory(path, size, trailing);
}

FILE *zh_fopen(const char *path, const char *mode)
{
    ++openCalls;
    assert(std::strcmp(path, "logs\\Perf.txt") == 0);
    assert(std::strcmp(mode, "wt") == 0);
    file = std::tmpfile();
    assert(file);
    return file;
}

int main()
{
#if TARGET_OS_IOS
    assert(directoryCalls == 0 && openCalls == 0);
    logger.log("too early");
    assert(directoryCalls == 0 && openCalls == 0);
#else
    assert(directoryCalls == 1 && openCalls == 1);
#endif
    GameLogic logic;
    TheGameLogic = &logic;
    logger.log("first\nmessage");
    logger.log("second %d", 2);
#if TARGET_OS_IOS
    TheGameLogic = nullptr;
    logger.log("too late");
#endif
    assert(directoryCalls == 1 && openCalls == 1);
    std::rewind(file);
    char line[128];
    assert(std::fgets(line, sizeof(line), file));
    assert(std::strcmp(line, "42:0 first message\n") == 0);
    assert(std::fgets(line, sizeof(line), file));
    assert(std::strcmp(line, "42:1 second 2\n") == 0);
    assert(!std::fgets(line, sizeof(line), file));
}
""", encoding="utf-8")
        # Shadow the host SDK's Apple target selection while exercising both paths.
        for is_ios in (0, 1):
            (work / "TargetConditionals.h").write_text(
                "#pragma once\n"
                "#ifdef __APPLE__\n#include_next <TargetConditionals.h>\n#endif\n"
                f"#undef TARGET_OS_IOS\n#define TARGET_OS_IOS {is_ios}\n",
                encoding="utf-8",
            )
            binary = work / "minilog-test.exe"
            subprocess.run([
                compiler, "-std=c++17", "-pthread", "-DDEBUG_LOGGING",
                "-include", "TargetConditionals.h",
                "-I", str(work), "-I", str(engine / "Include"),
                str(engine / "Source/Common/MiniLog.cpp"), str(driver),
                "-o", str(binary),
            ], cwd=work, check=True)
            subprocess.run([str(binary)], cwd=work, check=True)
    print("MiniLog regression passed for iPadOS and desktop paths")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="patched Reforged checkout")
    parser.add_argument("--compiler", default=os.environ.get("CXX", "c++"))
    args = parser.parse_args()
    test_minilog(args.upstream.resolve(), args.compiler)
