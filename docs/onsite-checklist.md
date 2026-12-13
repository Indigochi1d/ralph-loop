# 현장 체크리스트 (12/15, 10:30–11:30, 사람이 노트북을 쓰는 유일한 시간)

목표: 11:30에 `ralph.sh`를 켜고, 그 뒤로 노트북은 만지지 않는다.
"확인"이라고 적힌 항목은 Dream 문서상 **사람이 직접** 해야 하는 것이다. 에이전트에게 맡기지 않는다.

## 0. 장비 확인 (5분)
- [ ] 로봇팔 모델 확인 (reBot B601-DM인가? 아니면 `config/site.toml`의 `ik_arm`, 드라이버가 바뀐다)
- [ ] 로봇 PC가 Ubuntu인지, 카메라 3대(위쪽 1, 손목 2)와 E-stop이 있는지
- [ ] 런타임 LLM / STT API 키를 어떻게 받는지 (현장 제공 여부 → 없으면 직접 발급)

## 1. 설치 (10분, 로봇 PC)
```
# Dream 라이브러리 (docs/dream-api-notes.md 의 설치 블록), 그리고:
. ~/dream-env/bin/activate && pip install "dreamlabs[rebot]" pytest
git clone <this repo> ~/ralph-loop && cd ~/ralph-loop
ln -s ~/dream-env .venv            # ralph.sh 는 .venv/bin/python 을 쓴다
```
- [ ] Dream API 키 저장 (platform Setup API 페이지 step 2 스크립트, 사람이 직접 붙여넣기)
- [ ] `python -m pytest -q` 통과 (PYTHONPATH=src)

## 2. 로봇 설정 (15분)
- [ ] `dreamcli setup` 위저드에서 reBot 선택 → 팔·카메라 찾기 (팔 전원 OFF로 시작)
- [ ] reBot 드라이버 예제를 `drivers/seeed_rebot.py` 로 복사 (platform `/downloads/examples/seeed_rebot/seeed_rebot.py`)
      - 예제 안의 `CALIBRATION_IDS`, `JAW_DEG`(그리퍼 각도)는 **이 팔에서 측정한 값**으로 바꾼다
- [ ] `config/site.toml` 채우기: 각 팔 `port`(`ls -l /dev/serial/by-path/`), 카메라 `device`(`ls /dev/v4l/by-path/`)
- [ ] 관절 한계: `python scripts/rebot_limits.py` 출력 → `joint_min/joint_max` (값이 말이 되는지 사람이 확인)
- [ ] home 자세: dry-run 로그의 정지 상태 관절값 → `home`

## 3. 모델 깨우기 + 사람 확인 절차 (15분)
- [ ] `python -m ralph_robot wake` — `pool_warming`이면 기다린다 (최대 30분 → **가장 먼저 시작해 둘 것**)
- [ ] dry-run + 화면 확인 (**사람이 확인**):
  ```
  RALPH_ALLOW_ROBOT=1 RALPH_DRY_RUN=1 RALPH_DEBUG_VIEW=1 python -m ralph_robot demo --backend dream --text "빨간 블록 집어줘"
  ```
  출력된 주소를 열어 확인: 카메라가 각자 키에, 똑바로, 자연색, 움직임 반영 / 관절 rad / 그리퍼 0 닫힘~1 열림 / 프롬프트.
  맞으면 사람이 `python -m dream.input_check <id>` 실행.
- [ ] (권장) `python -m dream.check -- env RALPH_ALLOW_ROBOT=1 python -m ralph_robot demo --backend dream --text "빨간 블록 집어줘"`
  — "the workspace is clear"는 사람이 입력, E-stop에 손. 우리 루프와 맞지 않아 실패하면 결과를 기록하고 판단.
- [ ] 실제 1회: `RALPH_ALLOW_ROBOT=1 python -m ralph_robot demo --backend dream --text "빨간 블록 집어줘"` (E-stop에 손)

## 4. 명령 세트와 보정 (10분)
- [ ] 현장 물체를 보고 `config/commands.toml`에 명령 5~10개 확정 (`text_ko`, `setup`). `fake_goal`은 지워도 된다
- [ ] 카드 보정: `python -m ralph_robot calibrate-cards` 하면서 초록/빨강/노랑 카드를 차례로 보여준다
      → 카드는 `card_min_frac` 이상, 카드가 없을 땐 모두 그 아래가 되도록 `[judge]` HSV 조정
- [ ] 명령마다 시작 상태로 책상을 차리고 `python -m ralph_robot calibrate-ref --command c01` (c02, ...)
- [ ] 크레딧: 위 실제 1회의 비용으로 `[budget] max_dream_calls` 조정

## 5. 봉인하고 시작 (5분)
```
export RALPH_LLM_PROVIDER=openai RALPH_LLM_MODEL=<model> OPENAI_API_KEY=...     # 또는 anthropic
git add -A && git commit -m "on-site setup"
python scripts/guard.py seal
AGENT_CMD='<codex 또는 claude 명령>' BACKEND=dream ./ralph.sh
```
- [ ] 사람 역할 브리핑: 명령이 끝나면 **초록/빨강 카드**를 위쪽 카메라에 1초 이상 / 다음 명령의 시작 상태로 책상을
      차리고 손을 뺀다 / 잠깐 멈추려면 **노랑 카드**, 다시 시작은 **초록 카드** / 위험하면 **E-stop**
- [ ] 이제 노트북에서 손을 뗀다

## 15:00 이후
- `ralph.sh`가 라운드를 멈추고 `demo-best` 태그와 `poster/`를 만든다 (노트북 사용 가능 시간)
- 데모: `git checkout demo-best` 후 `RALPH_ALLOW_ROBOT=1 python -m ralph_robot demo --backend dream --voice`
