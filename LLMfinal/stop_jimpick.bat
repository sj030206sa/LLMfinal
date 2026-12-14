@echo off
call "%~dp0submission\jimpick.bat" stop %*
exit /b %errorlevel%
