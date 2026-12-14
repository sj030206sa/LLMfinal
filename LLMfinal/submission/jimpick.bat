@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0.." || exit /b 1
if defined JIMPICK_PYTHON goto specified
if exist ".local\python\3.14.10\python.exe" goto bundled
for %%P in ("%LOCALAPPDATA%\Programs\Python\Python314\python.exe" "%ProgramFiles%\Python314\python.exe") do (
    if exist "%%~P" (
        "%%~P" -E -s -B -c "import sys; sys.exit(sys.version_info[:3] != (3,14,10))" >nul 2>nul
        if not errorlevel 1 (
            set "jimpick_found=%%~P"
            goto available
        )
    )
)
echo CPython 3.14.10 x64를 찾지 못했습니다. README의 수동 설치 안내를 확인하세요.
echo 공식 설치 파일 33,498,520바이트 / 무료
echo https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe
set "result=1"
goto finish

:specified
"%JIMPICK_PYTHON%" -E -s -B -X utf8 -m submission.launcher %*
goto status
:bundled
".local\python\3.14.10\python.exe" -E -s -B -X utf8 -m submission.launcher %*
goto status
:available
"%jimpick_found%" -E -s -B -X utf8 -m submission.launcher %*
:status
set "result=%errorlevel%"
:finish
if not "%JIMPICK_NO_PAUSE%"=="1" pause
popd
exit /b %result%
