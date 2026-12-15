# 짐픽(JimPick) 실행 안내

짐픽은 여행 조건에 맞춰 준비물을 추천하고, 빠진 품목과 부족 수량을 확인하는 서비스입니다. 아래는 Windows x64 실행 안내입니다.

## 1. 프로젝트 받기

1. 화면 위쪽 경로에 보이는 두 `LLMfinal` 중 맨 왼쪽 파란색 [LLMfinal](https://github.com/sj030206sa/LLMfinal)을 눌러 저장소 첫 화면으로 이동합니다. 초록색 **Code(코드)**를 누르고 **Download ZIP(ZIP 다운로드)**을 선택합니다.
2. 받은 ZIP을 마우스 오른쪽 버튼으로 클릭하고 **모두 압축 풀기**를 선택합니다.
3. 압축을 푼 `LLMfinal-main` 안의 `LLMfinal` 폴더를 엽니다. `README.md`와 `setup_jimpick.bat`가 함께 보이면 맞는 폴더입니다.

## 2. 처음 한 번만 준비하기

아래 링크에서 필요한 파일을 받습니다. 모든 경로는 **`README.md`가 있는 안쪽 `LLMfinal` 폴더 기준**입니다. 그 안에 있는 `.local` 폴더는 그대로 사용하고, `downloads`나 `models` 하위 폴더가 없으면 만들어 주세요. 디스크 여유 공간은 6 GiB 이상을 권장합니다.

| 준비할 파일 | 설치 또는 저장 위치 |
| --- | --- |
| [Python 3.14.10 Windows x64 설치 파일](https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe) | Python 3.14.10 x64가 기본 위치에 이미 설치돼 있으면 건너뜁니다. 처음 설치할 때는 **Customize installation**을 선택한 뒤, 설치 위치 칸에 안쪽 `LLMfinal` 폴더의 전체 경로를 붙여 넣고, 그 끝에 `\.local\python\3.14.10`을 덧붙입니다. 설치 후 이 하위 폴더에 `python.exe`가 있으면 됩니다. |
| [llama.cpp b12359 Windows x64 Vulkan ZIP](https://github.com/ggml-org/llama.cpp/releases/download/b12359/llama-b12359-bin-win-vulkan-x64.zip) | `llama-b12359-bin-win-vulkan-x64.zip`을 압축 해제하지 않은 채 `.local/downloads/`에 넣습니다. |
| [Gemma 4 E4B IT QAT Q4_0 GGUF](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/4b4a2c1d584be7264f87aac328a1bc739ce81b6c/gemma-4-E4B_q4_0-it.gguf) · 약 5.15 GB | `.local/models/gemma-4-E4B_q4_0-it.gguf`에 넣습니다. |

## 3. 짐픽 실행하고 접속하기

### GPU 모드

1. `setup_jimpick.bat`를 더블클릭합니다. 압축 해제 여부를 물으면 `YES`를 입력하고 Enter를 누릅니다. **Vulkan 장치 확인 완료**가 표시되면 설정이 끝난 것입니다. 설정과 실행은 평소 사용하는 Windows 계정에서 이어서 진행합니다.
2. 설정이 끝나면 `start_jimpick.bat`를 더블클릭합니다.
3. **웹 서버 준비**가 뜨면 자동으로 열린 브라우저에서 짐픽을 사용합니다. 브라우저가 열리지 않으면 실행 창에 표시된 주소를 브라우저 주소창에 입력합니다.
4. 사용을 마치면 `stop_jimpick.bat`를 더블클릭합니다.

### CPU 모드

GPU 설정에서 Vulkan 장치를 확인하지 못했거나 CPU로 실행하려면 이 순서를 따릅니다. 위 표의 파일을 그대로 사용합니다. CPU로 추천을 시작할 때 가용 RAM 6,965 MiB 이상이 필요합니다.

1. 파일 탐색기에서 `README.md`가 있는 폴더를 열고, 위쪽 주소창에 `cmd`를 입력한 뒤 Enter를 누릅니다.
2. 열린 명령 창에 아래 명령을 한 줄씩 입력합니다. 설정 명령은 처음 한 번만 실행합니다. 압축 해제 여부를 물으면 `YES`를 입력합니다.

   ~~~bat
   setup_jimpick.bat --backend cpu
   start_jimpick.bat --backend cpu --port 8774
   ~~~

3. **웹 서버 준비**가 뜨면 자동으로 열린 브라우저에서 짐픽을 사용합니다. 브라우저가 열리지 않으면 실행 창에 표시된 주소를 브라우저 주소창에 입력합니다.
4. 사용을 마치면 같은 명령 창에서 `stop_jimpick.bat --port 8774`를 실행합니다.

### 실행이 안 될 때

- **실행 파일이나 모델을 찾을 수 없음** — ZIP과 모델의 파일명 및 위치를 2단계 표와 대조하고 설정을 다시 실행합니다. Python을 찾을 수 없으면 `python.exe`가 2단계의 설치 경로에 있는지 확인합니다.
- **브라우저에서 연결이 거부됨** — 실행 창에 **웹 서버 준비**가 표시된 뒤 그 창에 나온 주소를 엽니다. 실행 창에 오류가 나오면 해당 메시지를 확인합니다.

## 4. 예시로 체험하기

짐픽 화면에서 **AI 맞춤 추천 → 예시 입력 → 추천 요청**을 누릅니다. 첫 요청은 Gemma를 불러오는 시간이 포함됩니다. 추천이 나오면 체크리스트에서 챙긴 수량을 기록하고, AI 누락 검사와 자연어 일정 변경도 이용할 수 있습니다.

- [실행 환경 및 문제 해결](docs/RUN_ENVIRONMENT.md)
- [라이선스 및 외부 구성요소](licenses/THIRD_PARTY.md)
