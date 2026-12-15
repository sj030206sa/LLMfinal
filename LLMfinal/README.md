# 짐픽(JimPick) 실행 안내

여행 조건에 맞춰 준비물을 추천하고, 누락된 품목과 부족 수량을 확인하는 서비스입니다.

> **실행 순서** — GitHub에서 ZIP을 받아 압축을 풀고, 아래 안내에 따라 본인의 Windows x64 PC에서 짐픽을 시작합니다. `127.0.0.1`은 짐픽을 시작한 PC에서만 열리는 주소입니다. 서버가 준비된 뒤 그 PC의 브라우저 주소창에 입력하세요.

## 1. 처음 한 번만 준비하기

1. [저장소 첫 화면](https://github.com/sj030206sa/LLMfinal)에서 **Code → Download ZIP**을 누릅니다. 압축을 풀고 안쪽 `LLMfinal` 폴더를 엽니다. `README.md`와 `setup_jimpick.bat`가 보이는 위치입니다.
2. 아래 파일을 준비합니다. 표의 경로는 README가 있는 폴더 기준입니다. `.local` 하위 폴더가 없으면 만들어 주세요. 디스크 여유 공간은 6 GiB 이상을 권장합니다.
3. GPU로 실행할 경우 `setup_jimpick.bat`를 더블클릭합니다. 설정과 실행은 같은 Windows 계정에서 진행하세요. 런타임 ZIP 압축 해제 여부를 묻는 창에서 `YES`를 입력하면 파일을 확인한 뒤 압축을 풉니다. GPU 준비가 안 된 경우 아래 **CPU 모드**의 설정 명령을 사용합니다.

| 준비할 파일 | 설치 또는 저장 위치 |
| --- | --- |
| [CPython 3.14.10 Windows x64 설치 파일](https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe) | 이미 설치돼 있으면 그대로 사용합니다. 처음 설치한다면 설치 화면에서 **Customize installation**을 선택하고 이 프로젝트의 `.local/python/3.14.10/`에 설치합니다. |
| [llama.cpp b12359 Windows x64 Vulkan ZIP](https://github.com/ggml-org/llama.cpp/releases/download/b12359/llama-b12359-bin-win-vulkan-x64.zip) | ZIP을 그대로 `.local/downloads/`에 저장합니다. |
| [Gemma 4 E4B IT QAT Q4_0 GGUF](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/4b4a2c1d584be7264f87aac328a1bc739ce81b6c/gemma-4-E4B_q4_0-it.gguf) · 약 5.15 GB | `.local/models/gemma-4-E4B_q4_0-it.gguf`에 저장합니다. |

## 2. 실행하기

### GPU 모드

설정이 끝나면 `start_jimpick.bat`를 더블클릭합니다. **웹 서버 준비**가 표시되면 브라우저가 열립니다. 자동으로 열리지 않으면 실행한 PC의 브라우저 주소창에 `http://127.0.0.1:8773/`를 입력하세요. 종료하려면 `stop_jimpick.bat`를 더블클릭합니다.

### CPU 모드

압축을 푼 폴더를 파일 탐색기에서 열고, 주소 표시줄에 `cmd`를 입력해 명령 프롬프트를 엽니다. CPU 모드에도 위 표와 같은 파일이 필요합니다. 처음 한 번 설정한 뒤에는 시작 명령만 실행하면 됩니다.

~~~bat
setup_jimpick.bat --backend cpu
start_jimpick.bat --backend cpu --port 8774
~~~

**웹 서버 준비**가 표시되면 실행한 PC의 브라우저 주소창에 `http://127.0.0.1:8774/`를 입력합니다. 종료는 `stop_jimpick.bat --port 8774`입니다. CPU 모드는 시작 시 가용 RAM 6,965 MiB 이상이 필요하며 추천에 시간이 걸릴 수 있습니다.

## 3. 예시로 확인하기

**AI 맞춤 추천 → 예시 입력 → 추천 요청** 순서로 진행합니다. 첫 추천에서는 Gemma가 메모리에 올라갈 때까지 기다려 주세요. 추천이 나오면 체크리스트에서 챙긴 수량을 기록하고, **AI 누락 검사** 또는 **자연어 일정 변경**을 사용해 볼 수 있습니다.

**Windows 10 x64, GTX 1070, 시스템 RAM 16 GB** 환경에서 GPU와 CPU 전용 실행을 확인했습니다.

- [실행 환경 및 문제 해결](docs/RUN_ENVIRONMENT.md)
- [라이선스 및 외부 구성요소](licenses/THIRD_PARTY.md)
