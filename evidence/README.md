# 테스트를 하나씩 확인하는 방법

[실험 개요](../README.md) · [실패한 검사와 수정 이유](../docs/decisions.md) · [GitHub 실행 내역](https://github.com/pgwpgw/aws-linux-recovery-lab/actions)

## 같은 503에서 시작해 보기

```bash
make repair
python3 -m unittest discover -s tests -p test_repair.py -v
```

`make repair`의 `[active]`와 `[permission]`은 둘 다 `live=200 ready=503`이 두 번 찍힌다. 그다음 행동이 다르다.

- **내용이 달라진 경우** 원본이 정상이라면 한 번 교체하고 첫 화면까지 확인한다.
- **읽지 못한 경우** 실제로 파일이 손상됐는지 알 수 없다. 권한과 내용은 그대로 두고 멈춘다. 실험에서 권한을 원래대로 돌린 뒤에야 첫 화면이 200으로 돌아온다.

[실제 출력](repair.txt)과 [테스트](../tests/test_repair.py)의 `test_permission_denied_keeps_file_and_mode`를 같이 보면 이해하기 쉽다. 마지막에 200이 나왔다는 것만 확인하면 복구 함수가 중간에 권한을 바꿔도 놓친다. 그래서 이 테스트는 원래 권한으로 돌리기 **전**에 모드가 여전히 `0000`인지 먼저 확인한다.

## 어떤 실수가 생기면 어느 테스트가 실패하나?

저장소 최상위 폴더에서 `python3 -m unittest discover -s tests -p test_report.py -v`를 실행한다. 다른 묶음을 보려면 파일명만 바꾼다.

| 테스트 | 만들어 본 상황 | 확인하는 결과 |
| --- | --- | --- |
| [test_recovery.py](../tests/test_recovery.py) · 7개 | 활성 파일 삭제, 원본·기준값 손상, 빈 버전, 반복 복원, 두 서버가 모두 비정상인 모형 | 잘못된 원본으로 덮어쓰지 않는지, 복원 결과와 권한이 같은지, 실제 응답이 예상대로인지 |
| [test_repair.py](../tests/test_repair.py) · 7개 | 일시적인 실패, 프로세스 이상, 파일 누락, 권한 거부, 실행 중 기준값 변경 | 근거가 없으면 복구하지 않는지, 파일이 사라진 경우에는 검증한 원본으로 복원하는지 |
| [test_report.py](../tests/test_report.py) · 7개 | 첫 회차 35번째 요청의 응답 서버를 B에서 A로 바꾸거나 행을 삭제 | 오류 건수가 여전히 적더라도 제외 후 잘못 전달된 한 건이나 빠진 행을 찾아내는지 |
| [test_thresholds.py](../tests/test_thresholds.py) · 4개 | 중복 행, 잘못된 서버, 세 설정 비교, A가 빠질 때 처리 중이던 요청 | 행 수가 맞아도 중복을 찾는지, 늦게 온 응답을 잘못 전달된 새 요청과 구별하는지 |
| [test_support.py](../tests/test_support.py) · 3개 | 비어 있는 지표, 실제 0, ALB와 서버가 각각 보낸 오류 | 자료 없음과 0을 구분하고 알맞은 범위로 조회하는지 |
| [test_observe.py](../tests/test_observe.py) · 2개 | 가상 AWS 응답에서 새 서버가 합류하고 기존 서버는 등록 해제 중 | 새 서버의 정상 등록과 기존 서버의 등록 해제를 따로 세는지 |

총 30개다. HAProxy가 없으면 지연 응답 테스트를, root 계정이면 권한 거부 테스트를 건너뛴다. [일반 검사](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49290176955/job/151655268371)에서 HAProxy가 없어 건너뛴 테스트는 [HAProxy를 설치한 작업](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49290176955/job/151655268944)에서 실행했다.

### Terraform으로 검사한 부분

| 명령 | 실제로 확인하는 것 | 남아 있는 확인 |
| --- | --- | --- |
| `make package-check` | [부팅 모듈 테스트 2개](../infra/modules/bootstrap/tests/package.tftest.hcl). 스크립트와 기준 해시를 확인한다. [별도 셸 검사](../tests/bundle.sh)에서 임시 폴더에 두 번 설치해 파일도 대조한다 | EC2가 부팅되고 서비스가 뜨는지 |
| `make infra-check` | [모의 계획 6개](../infra/tests/architecture.tftest.hcl). 서버 수와 검사 경로, 포트와 디스크, 사설망, 대상 그룹 연결을 확인한다. 모든 IP에 개방하는 입력과 잘못된 계정 번호는 거부해야 한다 | 실제 계정의 권한, 서버 등록과 교체 시간, 요청 실패 여부 |

Terraform 1.12.2를 사용했다. `make package-check`는 일반 사용자로 실행한다. `make infra-check`는 공급자를 내려받지만 AWS에 자원을 만들지 않는다. [배포한다면 확인할 순서](../docs/aws-runbook.md)

## 기존 결과를 다시 세거나 새로 측정하기

```bash
make verify           # Python 검사, HTTP 복원, 저장된 CSV 비교, 가상 문의
make report           # 저장된 요청만 다시 집계
make proxy RUNS=1     # HAProxy가 상태를 확인하는 두 방식에 각각 60건씩 전송
make thresholds       # 장애 0.3초와 3초, 제외 조건 1회·2회·3회
make support          # 가상 문의만 실행
```

새 측정 결과는 `private/`에 남는다. 기존 CSV를 덮어쓰지 않는다. CPU 모델은 별도 의존성이 있어 [모델 실행 방법](../docs/model.md)에 분리했다.

## 실험별 원본과 결과

| 실험 | 쓴 데이터 | 확인한 결과 |
| --- | --- | --- |
| 첫 번째 비교 | [사용자 요청 600건](requests.csv) · [HAProxy 로그](haproxy.txt) | 정책별 300건 중 503이 75건과 20건 |
| 수정 전후 검사 | [수정 전](before.txt) · [수정 후](after.txt) | 빈 파일과 잘못된 라우팅이 처음에는 통과했고 수정 후 거부됨 |
| 수정 후 다시 비교 | [추가 요청 600건](recheck.csv) · [HAProxy 로그](recheck-haproxy.txt) | 정책별 300건 중 503이 75건과 19건 |
| 제외 기준 변경 | [별도 요청 1,395건](thresholds.csv) | 0.3초, 3초 장애를 5회씩 재현. 정책별로 한 회차 33건과 60건 |
| 파일 복구 | [다섯 가지 경우](repair.txt) | 원본 손상, 읽기 권한 문제, 기준 해시 누락 시 중단 |
| 모델 교체 | [CPU에서 보낸 HTTP 요청](model.txt) | 1과 7, 3과 8이 각각 뒤바뀐 두 버전을 거부하고 기존 모델 유지 |
| 기술지원 예시 | [가상 입력](../lab/support-cases.json) · [출력](support.txt) | ALB 응답, 대상 서버 응답, 자료 부족을 구분 |

## 요청별 CSV

기존 CSV의 `available`은 응답 시점의 가용 서버 수다. [기록 시점을 고친 뒤](../docs/decisions.md) 새로 생성한 CSV에서는 요청을 받을 때의 값을 쓴다.

- `run`은 몇 번째 반복인지, `sample`은 각 정책에 보낸 요청 순서다. `node`는 실제로 선택된 서버이고 `http`가 사용자 요청의 응답이다.
- `elapsed_ms`는 회차 시작부터의 경과 시간이다. `phase_ms`는 정상, 손상, 복구 단계가 시작될 때마다 0부터 다시 센다. 응답을 읽은 직후 측정했다.
- `down_ms`는 파일 손상 후 `/readyz` 풀의 가용 서버 수가 1로 처음 보인 때다. `up_ms`는 파일을 복구하고 2로 처음 보인 때다. 요청으로 관찰한 시각이라 내부 전환 시각과 차이가 있다.
- `thresholds.csv`로 계산한 `B_only_after_fix`는 파일 복원 후에도 가용 서버가 한 대이고 B가 응답한 요청 수다. 상태 확인 요청 자체는 사용자 요청 수에서 뺐다.

[초기 Python 모형의 24건](local.csv)은 순서가 고정된 회귀 테스트용이다. HAProxy 측정에 더하지 않았다.

## 처음 공개한 버전의 검사 기록

[당시 검사 출력](checks.txt)에는 Python 테스트 25개, 파일 복구, 세 실험 집계, ShellCheck, systemd 유닛 정적 검사, Terraform 형식 검사와 부팅 모듈 검사 결과가 있다. Terraform에서 만든 사용자 데이터를 임시 경로에 두 번 풀어 원본과 대조했다. systemd를 PID 1로 실행해 부팅한 결과는 없다.

환경은 Debian 13, Python 3.12.16, HAProxy 3.0.11, Terraform 1.12.2다. AI 실습에서만 scikit-learn 1.8.0을 추가했다. 서버와 HAProxy는 같은 호스트의 루프백 포트를 썼다.

### 로컬에서 멈춘 검사를 GitHub에서 다시 실행했다

PDF에 기록한 첫 시도에서는 AWS 공급자가 Unix 소켓을 열지 못해 [전체 구성 검사에 실패했다](aws-provider.txt). 부팅 모듈과 [리소스 필드를 대조한 로컬 모형](schema-only.txt)은 따로 확인했다. 공급자 자체가 시작되지 않았기 때문에 이 두 결과만으로는 전체 구성이 유효한지 알 수 없었다.

[GitHub Actions 첫 실행](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902)에서 같은 코드를 Ubuntu 환경에 올려 다시 검사했다.

- [구성 검사](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902/job/151441542277)에서 AWS 공급자 6.20.0이 설치됐고 `terraform -chdir=infra validate`가 통과했다. 모의 계획 5개와 부팅 모듈 테스트 2개, Python 테스트 25개도 통과했다.
- [HAProxy 재실행](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902/job/151441542597)에서는 두 회차에 걸쳐 경로별로 120건씩 보냈다. 503은 `/livez` 기준 30건, `/readyz` 기준 7건이었다. 로컬의 다섯 회차와는 별도 집계다.
- [CPU 모델 검사](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902/job/151441542441)에서는 7만 넣으면 통과하던 v4가 3을 8로 판정해 교체를 막았다. 나머지 손글씨 396장 중 339장을 맞힌 결과도 로컬과 같았다.

실제 AWS 계정에 자원을 만들거나 서버가 교체되는 과정은 확인하지 않았다. GPU와 Kubernetes도 이 실습에서 사용하지 않았다.
