# ralph-loop

랄프톤 트랙 1 (Dream Labs × Seeed Studio: Zero Shot Robots) 데모와, 그것을 노트북에 손대지 않고 개선하는 Ralph 루프.

관객이 한국어로 말하면 → 플래너가 영어 한 동작 단위 지시로 나누고 → Dream-1이 로봇팔을 움직이고 → 위쪽 카메라로
단계 완료를 확인한다. 루프의 코딩 에이전트는 `src/ralph_robot/tuning/`만 고치고, 점수는 사람의 카드로 매긴다.

- 스펙: `SPEC.md` · Dream API 요약: `docs/dream-api-notes.md` · 현장 절차: `docs/onsite-checklist.md`
- 루프: `ralph.sh` (에이전트 → 봉인 검사 → L0 테스트 → 커밋 → 라운드 → 요약), 에이전트 지시는 `PROMPT.md`, `LOOP_RULES.md`

## 로봇 없이 리허설
```
python3 -m venv .venv && .venv/bin/pip install numpy opencv-python-headless pytest
PYTHONPATH=src .venv/bin/python -m pytest -q
PYTHONPATH=src .venv/bin/python -m ralph_robot --evidence /tmp/ev round --backend fake --round 0
# 전체 루프 (봉인은 파일을 읽기 전용으로 만들므로 복사본에서 하는 것을 권장)
git commit -am wip && python scripts/guard.py seal
AGENT_CMD='<에이전트 명령>' BACKEND=fake MAX_ITERS=3 FREEZE_AT=23:59 ./ralph.sh
```
가짜 백엔드는 영어 한 동작 지시만 알아듣는 까다로운 팔과, 카드를 들고 책상을 다시 차리는 사람을 흉내 낸다.

## 파일
| 경로 | 루프가 수정 | 내용 |
|---|---|---|
| `src/ralph_robot/tuning/` | 예 | planner(한→영 단계), completion(완료 확인), policy(시간·재시도) |
| `src/ralph_robot/runner.py` | 아니오 | 라운드 실행, 증거 기록 |
| `src/ralph_robot/judge.py` | 아니오 | 카드·시작 상태 감지, 자동 판정(참고용) |
| `src/ralph_robot/safety.py` | 아니오 | ramp-in, 속도·관절 한계, 그리퍼 변화 제한 |
| `src/ralph_robot/backends/` | 아니오 | `fake`, `dream`(DreamClient 제어 루프) |
| `config/` | 아니오 | 현장 설정, 고정 명령 세트 |
| `tests/` | 아니오 | L0: 하네스와 tuning 계약 |
| `scripts/guard.py` | 아니오 | 봉인·검사·복원 |

현장에서 확인할 것(미검증): reBot 드라이버 연결, `seeed_faas` + `dream-1-beta` 설정의 정책 검증(실제 키 필요),
관절 한계, 음성 입력, Codex/Claude CLI 플래그.
