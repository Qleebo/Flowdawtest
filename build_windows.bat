@echo off
REM Flow DAW EXE v2 - double-click on Windows. Tries MSVC, then MinGW, then CMake.
REM Static CRT (/MT or -static), warnings as errors, no fast-math.
REM Usage: build_windows.bat [/nopause]
setlocal
cd /d %~dp0
echo Building Flow DAW EXE v2...
if exist FlowDAW.exe del FlowDAW.exe
where cl >nul 2>nul
if %ERRORLEVEL%==0 (
  echo Found MSVC
  cl /std:c++20 /O2 /W4 /WX /fp:precise /EHsc /MT /I src src\main.cpp /Fe:FlowDAW.exe /Fo:main.obj
  if %ERRORLEVEL%==0 if exist FlowDAW.exe goto :verify
  echo MSVC build failed, trying next compiler...
)
where g++ >nul 2>nul
if %ERRORLEVEL%==0 (
  echo Found MinGW
  g++ -std=c++20 -O2 -Wall -Wextra -Werror -fno-fast-math -static -I src src/main.cpp -o FlowDAW.exe
  if %ERRORLEVEL%==0 if exist FlowDAW.exe goto :verify
  echo MinGW build failed, trying CMake...
)
where cmake >nul 2>nul
if %ERRORLEVEL%==0 (
  echo Found CMake
  cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
  if %ERRORLEVEL%==0 cmake --build build --config Release
  if %ERRORLEVEL%==0 (
    if exist build\Release\FlowDAW.exe copy /y build\Release\FlowDAW.exe FlowDAW.exe >nul
    if not exist FlowDAW.exe if exist build\FlowDAW.exe copy /y build\FlowDAW.exe FlowDAW.exe >nul
  )
  if exist FlowDAW.exe goto :verify
  echo CMake build failed.
)
echo BUILD FAILED - no working compiler found, or compilation failed above.
echo Install VS2022 C++ workload or MSYS2 MinGW, open its developer prompt, re-run.
if not "%~1"=="/nopause" pause
exit /b 1
:verify
echo BUILD OK
FlowDAW.exe --verify
if %ERRORLEVEL% NEQ 0 (
  echo VERIFY FAILED
  if not "%~1"=="/nopause" pause
  exit /b 1
)
echo VERIFY OK - run: FlowDAW.exe --render out.wav
if not "%~1"=="/nopause" pause
exit /b 0
