# 어떤 결과를 어디에서 확인했나

저장된 결과를 다시 계산할 때는 `make report`를 쓴다. 기존 데이터를 건드리지 않고 새로 실행하려면 `make proxy`와 `make thresholds`를 사용한다. 새 결과는 `private/`에서 확인한다.

## 실험별 원본과 결과

| 실험 | 쓴 데이터 | 확인한 결과 |
| --- | --- | --- |
| 첫 번째 비교 | [사용자 요청 600건](requests.csv) · [HAProxy 로그](haproxy.txt) | 정책별 300건 중 503이 75건과 20건 |
| 수정 전후 검사 | [수정 전](before.txt) · [수정 후](after.txt) | 빈 파일과 잘못된 라우팅이 처음에는 통과했고 수정 후 거부됨 |
| 수정 후 다시 비교 | [추가 요청 600건](recheck.csv) · [HAProxy 로그](recheck-haproxy.txt) | 정책별 300건 중 503이 75건과 19건 |
| 제외 기준 변경 | [별도 요청 1,395건](thresholds.csv) | 0.3초, 3초 장애를 5회씩 재현. 정책별로 한 회차 33건과 60건 |
| 파일 복구 | [세 가지 경우](repair.txt) | 원본까지 손상됐을 때 교체 중단 |
| 모델 교체 | [CPU에서 보낸 HTTP 요청](model.txt) | 1과 7, 3과 8이 각각 뒤바뀐 두 버전을 거부하고 기존 모델 유지 |
| 기술지원 예시 | [가상 입력](../lab/support-cases.json) · [출력](support.txt) | ALB 응답, 대상 서버 응답, 자료 부족을 구분 |

## 요청별 CSV

- `run`은 몇 번째 반복인지, `sample`은 각 정책에 보낸 요청 순서다. `node`는 실제로 선택된 서버이고 `http`가 사용자 요청의 응답이다.
- `elapsed_ms`는 회차 시작부터의 경과 시간이다. `phase_ms`는 정상, 손상, 복구 단계가 시작될 때마다 0부터 다시 센다. 응답을 읽은 직후 측정했다.
- `down_ms`는 파일 손상 후 `/readyz` 풀의 가용 서버 수가 1로 처음 보인 때다. `up_ms`는 파일을 복구하고 2로 처음 보인 때다. 요청으로 관찰한 시각이라 내부 전환 시각과 차이가 있다.
- `thresholds.csv`의 `B_only_after_fix` 집계는 파일 복원 후에도 가용 서버가 한 대이고 B가 응답한 요청 수다. 상태 확인 요청 자체는 사용자 요청 수에서 뺐다.

[초기 Python 모형의 24건](local.csv)은 순서가 고정된 회귀 테스트용이다. HAProxy 측정에 더하지 않았다.

## 검증과 한계

[검사 출력](checks.txt)에는 Python 테스트 25개, 파일 복구, 세 실험 집계, ShellCheck, systemd 유닛 정적 검사, Terraform 형식 검사와 부팅 모듈 검사 결과가 있다. Terraform에서 만든 사용자 데이터를 임시 경로에 두 번 풀어 원본과 대조했다. systemd를 PID 1로 실행해 부팅한 결과는 없다.

환경은 Debian 13, Python 3.12.16, HAProxy 3.0.11, Terraform 1.12.2다. AI 실습에서만 scikit-learn 1.8.0을 추가했다. 서버와 HAProxy는 같은 호스트의 루프백 포트를 썼다.

### 로컬에서 멈춘 검사를 GitHub에서 다시 실행했다

PDF에 기록한 첫 시도에서는 AWS 공급자가 Unix 소켓을 열지 못해 [전체 구성 검사에 실패했다](aws-provider.txt). 부팅 모듈과 [리소스 필드를 대조한 로컬 모형](schema-only.txt)은 따로 확인했다. 공급자 자체가 시작되지 않았기 때문에 이 두 결과만으로는 전체 구성이 유효한지 알 수 없었다.

[GitHub Actions 첫 실행](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902)에서 같은 코드를 Ubuntu 환경에 올려 다시 검사했다.

- [구성 검사](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902/job/151441542277)에서 AWS 공급자 6.20.0이 설치됐고 `terraform -chdir=infra validate`가 통과했다. 모의 계획 5개와 부팅 모듈 테스트 2개, Python 테스트 25개도 통과했다.
- [HAProxy 재실행](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902/job/151441542597)에서는 두 회차에 걸쳐 경로별로 120건씩 보냈다. 503은 `/livez` 기준 30건, `/readyz` 기준 7건이었다. 로컬의 다섯 회차와는 별도 집계다.
- [CPU 모델 검사](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902/job/151441542441)에서는 7만 넣으면 통과하던 v4가 3을 8로 판정해 교체를 막았다. 나머지 손글씨 396장 중 339장을 맞힌 결과도 로컬과 같았다.

실제 AWS 계정에 자원을 만들거나 서버가 교체되는 과정은 확인하지 않았다. GPU와 Kubernetes도 이 실습에서 사용하지 않았다.
