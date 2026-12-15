# 짐픽(JimPick) 실행 안내

짐픽은 여행 조건에 맞춰 준비물을 추천하고 빠진 품목과 부족 수량을 확인하는 서비스입니다.

Windows x64에서 실행합니다. 프로젝트 ZIP을 푼 드라이브에 여유 공간을 6 GiB 이상 확보하는 것을 권장합니다. 처음에는 Python, llama.cpp ZIP, Gemma 모델이 필요합니다. 파일을 준비한 뒤 짐픽은 로컬에서 동작합니다.

## 1. 프로젝트 ZIP 받기

1. GitHub 화면 위쪽에 `LLMfinal / LLMfinal`이 보이면, 맨 왼쪽 파란색 [LLMfinal](https://github.com/sj030206sa/LLMfinal)을 누릅니다.
2. 저장소 첫 화면에서 초록색 **Code** 버튼을 누르고 **Download ZIP** 메뉴를 선택합니다.
3. 파일 탐색기의 **다운로드** 폴더에서 `LLMfinal-main.zip`을 마우스 오른쪽 버튼으로 클릭하고 **모두 압축 풀기**를 선택합니다.
4. 압축이 풀린 `LLMfinal-main` 안의 `LLMfinal` 폴더를 엽니다. `README.md`, `setup_jimpick.bat`, `start_jimpick.bat`가 함께 보이면 다음 단계로 진행합니다.

## 2. 처음 한 번만 준비하기

### Python 설치

기본 설치 위치에 Python 3.14.10 x64가 이미 있다면 이 단계는 건너뜁니다.

1. 파일 탐색기에서 `README.md`가 있는 폴더를 연 상태로 `Ctrl+L`을 누르고 `Ctrl+C`를 눌러 전체 경로를 복사합니다.
2. [Python 3.14.10 Windows x64 설치 파일](https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe)을 실행하고 **Customize installation**을 선택합니다.
3. **Optional Features** 화면에서 **Next**를 누릅니다. **Advanced Options** 화면의 설치 위치 칸에 1번에서 복사한 경로를 붙여 넣고, 끝에 `\.local\python\3.14.10`을 덧붙입니다.
4. **Install**을 누릅니다. 설치가 끝나면 프로젝트 안의 `.local\python\3.14.10` 폴더에 `python.exe`가 있는지 확인합니다.

### llama.cpp와 Gemma 파일 배치

1. `README.md`가 있는 폴더 안에서 `.local` 폴더를 엽니다. 그 안에 `downloads` 폴더와 `models` 폴더를 만듭니다. 이미 있다면 그대로 사용합니다.
2. [llama.cpp b12359 Windows x64 Vulkan ZIP](https://github.com/ggml-org/llama.cpp/releases/download/b12359/llama-b12359-bin-win-vulkan-x64.zip)을 받고, 파일을 압축 해제하지 않은 채 `.local\downloads`로 옮깁니다.
3. [Gemma 4 E4B IT QAT Q4_0 GGUF](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/4b4a2c1d584be7264f87aac328a1bc739ce81b6c/gemma-4-E4B_q4_0-it.gguf) 모델(약 5.15 GB)의 다운로드가 끝나면 `.local\models`로 옮깁니다.
4. 아래처럼 파일이 놓였는지 확인합니다. `.local`에 들어 있던 Python 소스 파일도 그대로 둡니다.

~~~text
LLMfinal/
├── README.md
├── setup_jimpick.bat
├── start_jimpick.bat
└── .local/
    ├── downloads/llama-b12359-bin-win-vulkan-x64.zip
    ├── models/gemma-4-E4B_q4_0-it.gguf
    └── python/3.14.10/python.exe   (프로젝트 폴더에 Python을 설치한 경우)
~~~

## 3. GPU 또는 CPU로 실행하기

### GPU 모드

Vulkan을 지원하는 GPU와 드라이버가 필요합니다. 평소 사용하는 Windows 계정으로 설정과 실행을 이어서 진행합니다.

1. `setup_jimpick.bat`를 더블클릭합니다. 압축 해제 여부를 물으면 `YES`를 입력하고 Enter를 누릅니다.
2. ZIP과 모델 파일을 검증하는 동안 기다립니다. **Vulkan 장치 확인 완료**가 나오면 설정이 끝난 것입니다. 이미 설정을 마친 뒤 다시 실행할 때는 이 단계까지 건너뜁니다.
3. `start_jimpick.bat`를 더블클릭합니다. **웹 서버 준비**가 뜨면 자동으로 열린 브라우저에서 짐픽 화면을 확인합니다. 브라우저가 안 열리면 실행 창에 표시된 주소를 브라우저 주소창에 입력합니다.
4. 사용을 마치면 `stop_jimpick.bat`를 더블클릭합니다.

### CPU 모드

GPU 실행이 어려우면 같은 준비 파일로 CPU 모드를 사용할 수 있습니다. 모델이 추천을 시작할 때 가용 RAM 6,965 MiB(약 6.8 GiB) 이상이 필요합니다.

1. 파일 탐색기에서 `README.md`가 있는 폴더를 열고, 위쪽 주소창에 `cmd`를 입력하고 Enter를 누릅니다.
2. 아래 설정 명령을 실행합니다. 압축 해제 확인이 나오면 `YES`를 입력합니다. **CPU 모드 파일 해시 검증 완료**가 나오면 설정이 끝난 것입니다.

   ~~~bat
   setup_jimpick.bat --backend cpu
   ~~~

3. 실행 창에 **Press any key to continue**가 나오면 아무 키나 눌러 명령 입력 화면으로 돌아갑니다. 설정이 끝나면 아래 시작 명령을 입력합니다. 다음부터는 설정 명령 없이 시작 명령만 사용합니다.

   ~~~bat
   start_jimpick.bat --backend cpu --port 8774
   ~~~

4. **웹 서버 준비**가 뜨면 자동으로 열린 브라우저를 사용합니다. 자동으로 안 열리면 실행 창에 표시된 주소를 브라우저 주소창에 입력합니다.
5. 사용을 마치면 같은 명령 창에서 `stop_jimpick.bat --port 8774`를 실행합니다. **Press any key to continue**가 보인다면 먼저 아무 키나 한 번 누릅니다.

## 4. 예시로 추천 확인하기

1. 짐픽 화면에서 **AI 맞춤 추천** 메뉴를 엽니다.
2. **예시 입력**을 누르고 화면 아래 **맞춤 준비물 추천받기** 버튼을 누릅니다. 첫 요청에는 모델을 메모리에 올리는 시간이 포함됩니다.
3. 결과 화면의 **Gemma 맞춤**과 **RAG 근거** 표시를 확인합니다. **나의 체크리스트**에서 챙긴 수량을 기록한 뒤 **AI 누락 검사**와 **자연어 일정 변경**도 이용할 수 있습니다.

## 5. 실행이 안 될 때

| 보이는 메시지 | 확인할 것 |
| --- | --- |
| Python을 찾지 못했습니다 | Python 3.14.10 x64가 설치됐는지 확인합니다. 프로젝트 폴더에 설치했다면 `.local\python\3.14.10\python.exe`가 있어야 합니다. |
| Vulkan 실행 파일 또는 DLL이 없습니다 | llama.cpp ZIP의 이름과 위치를 2단계와 대조합니다. 같은 Windows 계정으로 `setup_jimpick.bat`를 먼저 실행합니다. |
| Vulkan 장치를 확인하지 못했습니다 | GPU와 드라이버가 Vulkan을 지원하는지 확인합니다. CPU로 실행하려면 3단계의 CPU 명령을 사용합니다. |
| Gemma 파일이 없거나 크기가 다릅니다 | 모델 다운로드가 완료됐는지 확인하고, 파일 이름과 `.local\models` 위치를 2단계와 대조합니다. |
| 연결이 거부되었습니다 | 시작 명령에서 **웹 서버 준비**가 뜬 뒤 그 창에 표시된 주소를 사용합니다. 시작 과정에서 오류가 났다면 실행 창의 마지막 메시지를 확인합니다. |
| 포트를 다른 프로세스가 사용 중입니다 | 기존 프로세스를 그대로 두고 다른 포트로 실행할 수 있습니다. 예를 들어 GPU는 `start_jimpick.bat --port 8775`로 시작하고 `stop_jimpick.bat --port 8775`로 종료합니다. CPU에서도 `--port` 번호만 바꾸고 종료할 때 같은 번호를 사용합니다. |

- [실행 환경과 문제 해결](docs/RUN_ENVIRONMENT.md)
- [라이선스 및 외부 구성요소](licenses/THIRD_PARTY.md)
