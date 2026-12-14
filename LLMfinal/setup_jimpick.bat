@echo off
call "%~dp0submission\jimpick.bat" setup %*
exit /b %errorlevel%
