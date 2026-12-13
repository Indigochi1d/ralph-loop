# Dream-1 API — 해커톤 준비 노트

출처: https://docs.dreamlabs.ai (공개. 로컬 사본은 `docs/dream-docs-raw/`, git 미포함), platform.dreamlabs.ai (로그인 필요), 2026-12-13 확인.

## 한 줄 요약
카메라 이미지 + 로봇 관절 상태 + 텍스트 프롬프트를 보내면, Dream-1이 다음 48스텝의 동작(관절 목표값)을 돌려준다. 추가 학습 없이(zero-shot) 동작.

## 현장 로봇팔: Seeed reBot Arm B601-DM (추정이 유력)
- 플랫폼 Guided setup에 공식 지원 로봇으로 있음: "Bimanual 6-DoF arms with grippers · 14 action dims · 3 cameras · 30 Hz".
- 구성: 6관절 팔 2개 + 그리퍼, Damiao 모터, 팔마다 USB-to-CAN(시리얼 브리지) 어댑터, 24V 전원, E-stop.
- 카메라 3대: 상단(top/head) 1대 + 손목 2대(RealSense D405). 1280x720(16:9).
- 컴퓨터: Ubuntu 22.04 PC (USB4). **macOS에서는 robot setup 불가** (client만 3.10+면 돌아감).
- dream 라이브러리 내장 IK 모델 `ik: seeed_faas` 가 있음 → URDF/TCP 직접 측정 불필요할 가능성 높음.
- 드라이버 예제: `seeed_rebot.py` / `seeed_rebot.yaml` (platform `/downloads/examples/seeed_rebot/...`, API 키 필요). `pip install "dreamlabs[rebot]"` 필요.
- 주의: Seeed LeRobot 플러그인의 `connect()`/`disconnect()`는 팔을 움직임(영점 이동, 그리퍼 닫기). 예제는 이를 우회해 하위 버스를 직접 연다. 직접 호출 금지.

## 설치 (로봇 컴퓨터, Ubuntu)
```
cd ~ && curl -LsSf https://astral.sh/uv/install.sh | sh && export PATH="$HOME/.local/bin:$PATH" &&
uv venv --seed --python 3.12 --allow-existing ~/dream-env && . ~/dream-env/bin/activate &&
pip install --upgrade dreamlabs dreamlabs-client
```
- API 키(`dl_live_...`)는 `~/.dreamlabs/credentials`에 저장 (platform Setup API 페이지 step 2 스크립트). 코드에서 직접 넣지 않음.
- client 1.0.0 미만은 `DA-4000 client_outdated`로 거부됨.

## 두 가지 사용 방식
### A. Dream의 control loop (가장 빠름)
```
source ~/dream-env/bin/activate
dreamcli setup                 # 웹 위저드: 로봇 선택(reBot), 팔/카메라 찾기, station.yaml 작성 (팔 전원 OFF 상태로 시작)
dreamcli robot run --task "pick up the cup" --dry-run --view   # 팔 안 움직임, 모델 입력 확인 페이지
dreamcli robot run --task "..."                                  # 실제 실행 (E-stop에 손)
dreamcli robot up --view       # Live View(platform /live)에서 프롬프트 입력 → Start/Stop
dreamcli robot report          # 실행 후 진단 (~/.dreamlabs/last-run.csv)
```
- YAM이 아니면 모델을 명시해야 함: `--checkpoint dreamlabs/dream-1-beta` (또는 Live View 모델 메뉴).

### B. 내 control loop (`dream.DreamClient`)
```python
with dream.DreamClient() as client:
    client.policy({"checkpoint": "dreamlabs/dream-1-beta", "embodiment": EMB, "ik": {"arm": ..., "head": "eef"}})
    client.set_observation(frames, observation)   # 매 카메라 틱, 즉시 리턴
    action = client.get_action()                  # 별도 스레드, 한 번에 하나
    action["q_r_chunk"], action["q_l_chunk"]      # 48 x 7: 관절 6개(rad) + 그리퍼(0 닫힘~1 열림)
    client.reset_episode()                        # 새 태스크마다
```
- 입력: `prompt`, `state.right_arm`(6, rad), `state.right_gripper`(1, 0~1), left 동일. 손 포즈(`eef_xyz`, `eef_rot6`)는 `ik`가 자동 추가 — 직접 보내면 거부.
- 프레임: `video.overhead`, `video.wrist_l`, `video.wrist_r`. 320x176 JPEG(q85) base64 문자열. 16:9, BGR→인코딩 시 색 확인. 클라이언트가 5fps로 최근 9장 유지.
- 출력 재생: 20 rows/s (48행 = 2.4초). `client.refill_due(executed, remaining)`로 미리 다음 청크 요청. 이미 지난 행은 건너뜀.
- 세션: 10초 동안 요청 없으면 만료 → `DreamSessionExpired`. 연속 3회 후 0.7초당 1회 rate limit.
- 비-YAM 팔의 base 모델은 관절이 아닌 손 포즈만 답함(`action.<side>_arm`은 null) → `head: "eef"` + 우리 IK로 관절 변환.

## 안전 (모델/클라이언트는 아무것도 제한하지 않음)
- 새 청크마다 측정 자세에서 2초 이상 ramp-in, 관절당 ≤ 0.5 rad/s.
- 엔드이펙터 ≤ 0.6 m/s, 그리퍼 행당 ≤ 0.05 변화, 관절 한계 준수.
- 카메라 프레임이 0.2초보다 오래되면 hold. E-stop 항상 손 닿는 곳에.

## 에이전트 규칙 (문서가 명시)
- 팔이 처음 움직이기 전, 사람이 `--view` 페이지를 직접 보고 확인해야 함: 카메라 키/방향/색, 관절 rad, 그리퍼 0~1, 프롬프트. 에이전트가 대신 확인하거나 `python -m dream.input_check` 실행 금지.
- TCP(그리퍼 끝점)는 사람이 `dreamcli tcp`로 측정. 에이전트가 추정 금지. (reBot은 내장 `seeed_faas` 사용 시 해당 없을 가능성)
- `python -m dream.check -- python my_loop.py`: 루프 진단. "the workspace is clear"는 사람이 입력해야 함.

## 에러 처리
| 에러 | 대응 |
|---|---|
| `DreamServerError` `pool_warming` | 모델 기동 중. `retry_after_s`(30s) 대기 후 재시도. 콜드 스타트 최대 ~30분 → **행사 당일 아침 일찍 한 번 호출해서 깨워둘 것** |
| `rate_limited` | 0.7s 대기 |
| `DreamTimeout` / `DreamProtocolError` | hold, 1s 후 재시도 |
| `DreamSessionExpired` | 행 버리고 재요청, ramp-in |
| `DreamAuthError` | 키/크레딧 문제, 중단 |
| `DreamObservationError` / `DreamBadRequest` | 입력 형식 오류, 메시지가 키 이름을 알려줌 |

## 비용
- 성공한 `get_action` 1회당 모델 가격만큼 차감, 실패는 무료. 현재 계정 $10 크레딧, 월 한도 $100. 해커톤에서 트랙 1 팀에 $150 추가 지급.

## 사전 연습 (Mac에서 가능한지 미확인)
- `dreamcli example yam-mujoco`: MuJoCo 시뮬(YAM 2팔). 디스플레이 필요. 크레딧 사용.
- 플랫폼 Sandbox: 브라우저에서 시뮬 로봇 조종, 하드웨어 불필요.
- 문서 MCP 서버: `claude mcp add --transport http dreamlabs-docs "$DREAM_API_URL/mcp" --header "Authorization: Bearer $DREAM_API_KEY"`
