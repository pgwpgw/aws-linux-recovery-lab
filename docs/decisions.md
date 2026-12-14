# 실험하면서 바꾼 것들

[처음에는 상태 파일과 임시 파일을 올리지 않도록 설정했다](https://github.com/pgwpgw/aws-linux-recovery-lab/commit/c8f08c58472139a92709cd3562b6c1d73d37dff1). [다음 커밋](https://github.com/pgwpgw/aws-linux-recovery-lab/commit/8f798d050096413e95a4d3bc789519ce9d6f210a)에 로컬 실험을 한꺼번에 올렸다. 여기 들어간 66개 파일 중 15개는 실험 기록 폴더에, 9개는 문서와 그림 폴더에 있다. 초기 실험 과정은 커밋으로 나뉘어 있지 않아 [수정 전](../evidence/before.txt)과 [수정 후](../evidence/after.txt)의 출력으로 비교할 수 있다.

| 막힌 지점 | 다음에 확인한 것 | 기록 |
| --- | --- | --- |
| 로컬에서 Terraform의 AWS 공급자가 시작되지 않았다 | GitHub의 Ubuntu 환경에서 같은 구성을 검사했다 | [실패 로그](../evidence/aws-provider.txt) · [첫 실행](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49226957902) |
| 파일 내용을 바꾸지 않아도 503이 나왔다 | 읽기 권한과 기준 해시 파일을 따로 확인했다 | [복구 조건 수정](https://github.com/pgwpgw/aws-linux-recovery-lab/commit/7775fdc5519fab7ebea9fbd013afa42d3a97f7bb) |
| A를 뺐는데 A의 응답이 기록됐다 | A의 응답을 기다리는 동안 가용 서버 수가 바뀔 수 있는지 재현했다 | [실패한 검사](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49289368986/job/151652438473) · [기록 시점 수정](https://github.com/pgwpgw/aws-linux-recovery-lab/commit/56a3389fa2e87036e858af910f040dbf5a285f83) |
| 포트와 서버 수만 검사하면 연결 대상이 달라도 놓칠 수 있었다 | 리스너와 Auto Scaling 그룹이 같은 대상 그룹을 가리키는지 비교했다 | [모의 계획 검사 추가](https://github.com/pgwpgw/aws-linux-recovery-lab/commit/cf8e5b040b7ea85af39d1e477c777f271c31a491) |

## A를 뺀 뒤에 A의 응답이 올 수 있을까?

GitHub에서 3초간 파일을 손상시켰다. 세 번 연속 실패하면 서버를 빼는 설정에서 23번째 요청이 검사에 걸렸다.

```text
ValueError: Expected B during isolation at (3000, 1, 'fall3', 23)
```

[당시 로그](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49289368986/job/151652438473)에는 A가 빠질 때 `1 sessions active`가 남아 있었다. 이 문구만으로 23번째 요청이 언제 들어왔는지는 알 수 없었다. 그래서 [지연 응답 테스트](../tests/test_thresholds.py)에서 순서를 직접 정했다.

1. A가 첫 요청을 받으면 답을 잠시 보류한다. 그동안 상태 검사에는 503을 보낸다.
2. 다음 요청을 B가 처리하고, 가용 서버 수가 1로 표시될 때까지 기다린다.
3. 그제야 A의 첫 요청에 503을 돌려준다.

| 관찰한 요청 | 응답할 때 서버 수를 읽은 경우 | 요청을 받을 때 서버 수를 저장한 경우 |
| --- | --- | --- |
| 먼저 들어와 늦게 끝난 요청 | A · 1대 · 503 | A · 2대 · 503 |
| A가 빠지고 나서 들어온 요청 | B · 1대 · 200 | B · 1대 · 200 |

이전 설정으로는 첫 번째 요청이 마치 A가 빠지고 나서 들어온 것처럼 보였다. [HAProxy 설정](../lab/haproxy.cfg.in)에서 요청을 처리할 때 `nbsrv` 값을 저장해 뒀다가 응답 헤더에 넣도록 바꿨다. 가용 서버가 한 대일 때 새로 들어온 요청이 A에 가면 여전히 [검사가 실패한다](../scripts/thresholds.py).

같은 증상을 만들 수 있다는 것은 확인했다. 원래 실패한 요청의 시작 시점은 기록되지 않아 그 한 건의 원인까지 확정할 수는 없다. 앞서 저장한 CSV도 당시의 값 그대로 뒀다.

### 같은 입력으로 수정 전후 비교하기

Git 이력이 있는 저장소에서 Linux 일반 사용자로 실행한다. Python 3, Bash, Git, tar, GNU coreutils와 HAProxy가 필요하다. 아래 명령은 임시 폴더 두 곳에 같은 테스트를 풀고 첫 번째 폴더의 HAProxy 설정만 이전 버전으로 돌린다.

```bash
(
  set -euo pipefail
  command -v haproxy
  tmp=$(mktemp -d)
  trap 'rm -rf -- "$tmp"' EXIT
  for version in before after; do
    mkdir "$tmp/$version"
    git archive 56a3389 -- tests scripts lab linux evidence | tar -x -C "$tmp/$version"
  done
  git show 7775fdc:lab/haproxy.cfg.in > "$tmp/before/lab/haproxy.cfg.in"
  run_case() {
    (cd "$tmp/$1" && python3 -m unittest discover -s tests -p test_thresholds.py -k slow_response -v)
  }
  if run_case before > "$tmp/before.log" 2>&1; then
    echo 'Expected the old configuration to fail' >&2
    exit 1
  fi
  grep -F "('A', 1, 503) != ('A', 2, 503)" "$tmp/before.log"
  run_case after
)
```

첫 번째 출력에서 `('A', 1, 503) != ('A', 2, 503)`을 확인한다. 두 번째 실행에서는 같은 테스트가 통과해야 한다. [수정 후 GitHub 실행](https://github.com/pgwpgw/aws-linux-recovery-lab/actions/runs/49290064885/job/151654888988)

## 실패를 몇 번까지 기다릴까?

처음에는 HAProxy 설정의 `fall`을 2로 뒀다. 1이나 3과 비교한 근거가 없었다. 그래서 **잠깐 깨졌다가 돌아오는 파일**과 **몇 초 동안 계속 깨진 파일**을 나눠 봤다.

[실험 코드](../scripts/thresholds.py)는 같은 서버 A와 B를 바라보는 세 풀을 만든다. 셋 다 `/readyz`를 500ms 간격으로 확인하고 두 번 성공하면 다시 받는다. 빠지는 기준만 1회, 2회, 3회로 바꿨다. 각 풀에는 약 100ms마다 일반 요청을 보냈다. 손상 시간별로 다섯 번씩 반복했다.

| A를 제외하는 조건 | 0.3초 손상 중 503 | 짧은 장애에서 A가 빠진 회차 | 3초 손상 중 503 |
| --- | ---: | ---: | ---: |
| 1회 실패 | 6 / 15 | 2 / 5 | 9 / 150 |
| 2회 연속 실패 | 8 / 15 | 0 / 5 | 18 / 150 |
| 3회 연속 실패 | 8 / 15 | 0 / 5 | 33 / 150 |

**1회가 좋은 점도 있었다.** 긴 장애에서 2회보다 실패가 9건 적었다. 다만 0.3초 장애 실험에서 파일을 복원한 뒤에도 가용 서버가 B 한 대뿐인 응답이 총 15건 있었다. 2회와 3회 설정에서는 이 값이 0이었다.

이 실습에서는 잠깐의 파일 교체로 처리할 서버가 한 대뿐인 상황을 줄이고 싶었다. 짧은 장애에서 결과가 같은 2회와 3회 중에서는 긴 장애 때 실패가 적은 2회를 선택했다. 사용자 요청 하나의 실패 비용이 아주 크면 우선순위를 다르게 둘 수 있다.

이 표는 **추가 비교 실험**이다. 처음 600건을 보낸 실험과 분모가 다르다. 0.3초는 검사 주기보다 짧아 상태 확인과 우연히 겹쳤는지에 영향을 많이 받는다. AWS ALB는 10초 간격으로 설정해 두었으니 로컬의 시간 수치를 그대로 적용할 수 없다.

```bash
python3 -m scripts.thresholds --read evidence/thresholds.csv
make thresholds
```

[1,395개 응답](../evidence/thresholds.csv)에서 `fault_ms`는 목표 손상 시간이다. `phase_ms`는 각 단계 시작 후 응답을 읽기까지의 실제 시간이다. 두 번째 명령은 `private/thresholds.csv`에 새로 쓴다.

## 빈 배포 파일이 정상으로 통과했다

파일을 망가뜨리는 시점을 바꿔 봤다. 서버를 띄운 다음에 바꾸면 바로 알아챘는데, 패키지를 만들기 **전부터 비어 있으면** Terraform이 계획을 만들었고 서버도 정상으로 응답했다.

```text
/readyz 200 {'ready': True}
/ 200 {'release': ''}
```

기존 코드는 배포할 파일에서 바로 해시를 계산했다. 아무것도 없는 파일에도 해시가 생기기 때문에 파일과 그 해시를 같이 보내면 비교에 통과한다.

1. [부팅 모듈](../infra/modules/bootstrap/main.tf)에서 `release-1.0.0`처럼 숫자 세 묶음으로 된 버전 표기인지 확인한다.
2. 미리 정한 [기준 해시](../linux/release.sha256)와 파일을 비교한다. 형식이 맞는 `release-1.0.1`로 바꿔도 기준값이 그대로면 배포 준비 단계에서 멈춘다.
3. [서버](../linux/server.py)와 [파일 복원](../linux/restore.sh)에도 형식 검사를 넣었다. 따로 빈 파일과 그에 맞는 해시를 만들어 서버에 직접 넣어도 이제 `/readyz`와 `/`는 503이다.

목표는 실수로 빈 파일이나 엉뚱한 버전을 넣는 일을 줄이는 것이다. 내용을 바꾼 사람이 기준값까지 바꿀 수 있으므로 서명과 같은 보장은 없다. 정상적인 버전 업데이트라면 파일 내용부터 확인하고 `sha256sum linux/release.txt` 결과를 검토해 두 파일을 함께 변경한다.

## A를 제외했다고 해 놓고도 검사가 통과했다

[원본 CSV](../evidence/requests.csv)의 첫 회차 35번째 `/readyz` 정책 요청은 `B, 1, 200`이었다. 검사할 때만 메모리에서 `A, 1, 503`으로 바꿨다. A가 빠진 구간에 A로 요청이 간 상황이다. 원본 행은 그대로다.

예전 검사는 가용 서버가 줄어든 적이 있는지, 오류 합계가 줄었는지를 확인했다. 한 건을 바꿔도 두 조건이 여전히 맞았다. 그래서 [새 검사](../scripts/report.py)는 A가 제외된 뒤 다시 들어올 때까지 각 요청이 B로 갔는지 살핀다. 다른 회차의 성공으로 한 번의 실패가 가려지지 않도록 했다.

```text
PASS: run 1 /readyz sample 35: A isolated, expected B until recovery
```

여기서 PASS는 의도적으로 넣은 잘못된 행을 검사가 잡았다는 뜻이다. 두 대 중 A만 손상시키는 실험에서만 쓸 수 있는 규칙이다. 일반 서비스에서는 가용 서버 수만으로 어느 서버가 빠졌는지 알 수 없다.

[수정 전](../evidence/before.txt) · [수정 후](../evidence/after.txt) · [같은 입력을 만드는 코드](../scripts/regression.py)

현재 코드에서 `make regression`을 실행하면 수정 후 상태를 재검사한다. 이전 상태는 당시 실행한 출력을 남겼다.
