# 웹 서버는 살아 있는데 왜 503이 날까?

Linux 웹 서버가 읽는 파일 한 줄을 바꿨다. 같은 포트에 요청을 세 번 보냈더니 한 곳에서만 200이 돌아왔다.

```text
/livez   200
/readyz  503
/        503
```

`/livez`는 요청을 받으면 바로 200을 보낸다. 첫 화면과 `/readyz`는 둘 다 `active.txt`를 읽는다. 그래서 `/livez`만 보면 사용자가 겪는 오류를 놓친다.

서버를 재시작하지 않고 파일만 고쳐 봤다. 그다음엔 서버를 한 대 더 띄워서 고치는 동안 요청을 얼마나 대신 받을 수 있는지 확인했다.

[초기 실험 PDF](docs/recovery-lab.pdf) · [실험을 진행한 순서와 수정 기록](docs/decisions.md) · [테스트와 원본 기록](evidence/README.md) · [GitHub Actions](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/workflows/checks.yml)

## 먼저 한 대에서 고쳐 보기

Linux에서 Python 3.9 이상, Bash, GNU coreutils, curl, Make가 있으면 아래 두 명령부터 실행할 수 있다. 임시 폴더와 로컬 포트만 쓴다.

```bash
bash scripts/inspect.sh
make repair
```

첫 명령은 파일을 손상시켰다가 정상 원본으로 교체한다. 프로세스 번호는 그대로였고 첫 화면이 다시 200을 보냈다.

그런데 파일 내용을 그대로 두고 읽기 권한만 없애도 똑같은 503이 나왔다. 이때는 파일을 복사할 이유가 없다. 두 번째 명령에서 `[active]`와 `[permission]`을 비교하면 차이가 보인다. 권한 실험은 일반 사용자로 실행한다.

| 처음 읽을 코드 | 확인할 부분 |
| --- | --- |
| [서버가 503을 반환하는 조건](linux/server.py) | `do_GET`에서 세 경로가 갈라지는 지점 |
| [복구를 멈추는 조건](scripts/repair_drill.py) | `repair`에서 파일이 없을 때와 읽을 수 없을 때의 차이 |
| [파일을 바꾸는 순서](linux/restore.sh) | 원본을 임시 파일로 복사하고 해시와 버전 형식을 확인한 뒤 교체하는 이유 |

[다섯 가지 실행 결과](evidence/repair.txt) · [권한 오류를 고친 과정](docs/incident.md)

## 서버 두 대에서 비교하기

처음 짠 파이썬 코드는 상태 검사 사이에 요청을 두 번씩만 보냈다. `/readyz`를 기준으로 [12건 중 한 건](evidence/local.csv)이 실패했다. 요청을 더 자주 보내면 어떻게 될까?

그래서 같은 Linux 호스트에 A와 B를 띄우고 [HAProxy](lab/haproxy.cfg.in)에 요청을 맡겼다. 상태 검사는 0.5초마다, 사용자 요청은 약 0.1초마다 보냈다. 두 그룹 모두 A의 파일만 손상시키고 상태 확인 경로를 다르게 뒀다.

![첫 회차에 경로별로 60건을 보냈다. 주황색 표시가 A에서 나온 503이다.](assets/trace.svg)

| 첫 다섯 회차 합계 | `/livez`로 검사 | `/readyz`로 검사 |
| --- | ---: | ---: |
| 전체 요청 300건 중 503 | 75건 | 20건 |
| 손상 구간 150건 중 B가 처리한 요청 | 75건 | 130건 |

실패가 55건 줄었고 그만큼 B가 더 일했다. B가 얼마나 더 버틸 수 있는지는 측정하지 않았다. 왜 실패가 20건이나 남았을까? 상태 검사에서 두 번 연속 실패할 때까지 A도 요청을 받았다. [원본 600건](evidence/requests.csv)을 보면 첫 회차에는 파일 손상 후 603ms에도 A가 503을 보냈다.

한 번만 실패해도 A를 빼면 3초 장애 때 오류가 더 줄었다. 다만 0.3초 장애에서도 다섯 번 중 두 번은 A가 빠졌다. 잠깐의 오류로 서버 한 대를 빼는 일을 줄이고 싶어 두 번으로 정했다. [1회·2회·3회 비교표](docs/decisions.md#실패를-몇-번까지-기다릴까)

```bash
make report           # 저장한 CSV 다시 집계
make proxy RUNS=1     # 새 요청 120건 전송, HAProxy 필요
```

## A를 뺐는데도 A에서 답이 왔다

[GitHub에서 23번째 요청이 검사에 걸렸다.](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49289368986/job/151652438473) 서버가 한 대만 남았는데 응답한 서버는 A였다. A가 제외되기 전에 받은 요청을 뒤늦게 처리한 경우도 이런 기록을 남길 수 있었다.

첫 요청에 대한 A의 응답을 늦춰 그 사이에 B만 남는 상황을 만들었다. 응답할 때 세던 서버 수를 요청이 들어올 때 저장하도록 바꾸자 먼저 도착한 요청과 제외 후에 들어온 요청을 구별할 수 있었다.

[재현 방법과 변경 전후](docs/decisions.md) · [설정 변경](https://github.com/pgwpgw/aws-linux-recovery-lab/commit/56a3389fa2e87036e858af910f040dbf5a285f83) · [재검사 결과](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49290064885/job/151654888988)

## AWS에서는 어떻게 복구할까?

이 서버는 따로 보존할 데이터가 없다. AWS에서는 인스턴스 안에서 파일을 고치는 대신, ALB가 `/readyz`를 확인하고 Auto Scaling 그룹이 비정상 인스턴스를 교체하도록 Terraform 구성을 작성했다.

ALB와 Auto Scaling 그룹의 설정이 같은 대상 그룹을 가리키는지 [모의 계획으로 검사했다](infra/tests/architecture.tftest.hcl). **실제 AWS에 배포하지 않았다.** 로컬에서 측정한 시간과 오류 건수는 이 구성의 복구 성능을 나타내지 않는다.

[구성도와 선택 이유](docs/design.md) · [배포 후 확인할 값과 정리 절차](docs/aws-runbook.md) · [Terraform 검사 결과](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49290176955/job/151655268371)

### 추가 연습

- [기술지원 가상 문의](docs/support.md)에서 서버 오류 8건 중 고객이 본 503이 몇 건인지 확인하려면 어떤 자료가 필요한지 정리했다.
- [CPU 추론 실험](docs/model.md)에서는 정상 응답을 보내면서 숫자 7을 1로 읽는 모델을 만들고, 교체 전에 어떤 입력으로 검사할지 비교했다.
