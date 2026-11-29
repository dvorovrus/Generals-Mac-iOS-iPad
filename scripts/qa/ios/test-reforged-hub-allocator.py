"""Compile the experimental Hub operators and check both directions of ownership."""

import os
from pathlib import Path
import subprocess
import tempfile


root = Path(__file__).resolve().parents[3]
source = (root / "Core/GameEngine/Source/Common/System/GameMemory.cpp").read_text(encoding="utf-8")
operators = source[source.index("static void *hubSystemNew"):source.index(
    "#else\nvoid *operator new(size_t size)")].strip()

with tempfile.TemporaryDirectory() as directory:
    work = Path(directory)
    (work / "operators.cpp").write_text("#include <cstdlib>\n#include <new>\n" + operators,
                                       encoding="utf-8")
    (work / "test.cpp").write_text(r"""
#include <cassert>
#include <cstdlib>
#include <filesystem>
#include <new>
#include <string>

void operator delete(void *, std::size_t) noexcept;
void operator delete[](void *, std::size_t) noexcept;
void *operator new(std::size_t, const char *, int);
void *operator new[](std::size_t, const char *, int);

int main()
{
    const std::size_t bytes = 4096;
    auto *scalar = static_cast<unsigned char *>(::operator new(bytes));
    for (std::size_t i = 0; i < bytes; ++i)
        assert(scalar[i] == 0);
    std::free(scalar);
    std::free(::operator new(0));
    std::free(::operator new[](bytes));
    std::free(::operator new(bytes, __FILE__, __LINE__));
    std::free(::operator new[](bytes, __FILE__, __LINE__));
    std::free(::operator new(bytes, std::nothrow));
    std::free(::operator new[](bytes, std::nothrow));
    ::operator delete(std::malloc(bytes));
    ::operator delete[](std::malloc(bytes));
    ::operator delete(std::malloc(bytes), bytes);
    ::operator delete[](std::malloc(bytes), bytes);

    const std::string raw = std::filesystem::current_path().string() + "/././././././././././././.";
    auto canonical = std::filesystem::canonical(raw.c_str());
    assert(canonical == std::filesystem::canonical(std::filesystem::current_path()));
}
""", encoding="utf-8")
    compiler = os.environ.get("CXX", "clang++")
    executable = work / "allocator-test"
    subprocess.run([compiler, "-std=c++17", "operators.cpp", "test.cpp", "-o", str(executable)],
                   cwd=work, check=True)
    subprocess.run([str(executable)], cwd=work, check=True)
