@echo off
REM Flow DAW EXE v2 - double-click on Windows. Tries MSVC, then MinGW, then CMake. No fast-math.
setlocal
echo Building Flow DAW EXE v2...
where cl >nul 2>nul
if %ERRORLEVEL%==0 (
  echo Found MSVC
  cl /std:c++20 /O2 /W4 /fp:precise /EHsc /I src src\main.cpp /Fe:FlowDAW.exe
  if exist FlowDAW.exe ( echo BUILD OK MSVC & FlowDAW.exe --verify & goto :end )
)
where g++ >nul 2>nul
if %ERRORLEVEL%==0 (
  echo Found MinGW
  g++ -std=c++20 -O3 -Wall -Wextra -fno-fast-math -I src src/main.cpp -o FlowDAW.exe
  if exist FlowDAW.exe ( echo BUILD OK MinGW & FlowDAW.exe --verify & goto :end )
)
where cmake >nul 2>nul
if %ERRORLEVEL%==0 (
  cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
  cmake --build build --config Release
  copy build\Release\FlowDAW.exe FlowDAW.exe 2>nul
  copy build\FlowDAW.exe FlowDAW.exe 2>nul
  if exist FlowDAW.exe ( echo BUILD OK CMake & FlowDAW.exe --verify & goto :end )
)
echo BUILD FAILED - no compiler found. Install VS2022 C++ or MSYS2 MinGW, then re-run.
:end
pause
