@echo off
call "%~dp0submission\jimpick.bat" start %*
exit /b %errorlevel%
