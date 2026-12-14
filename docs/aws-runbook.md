# AWS에서 서버 한 대가 교체됐다는 걸 어떻게 확인할까?

[실험 개요](../README.md) · [네트워크와 교체 조건](design.md) · [로컬 장애 기록](incident.md)

**현재까지는 Terraform 구성과 모의 계획을 검사했다.** 실제 AWS 계정에 배포하지 않았다. 아래 1~6단계는 비용이 드는 실습 절차다.

## 배포 전에도 확인할 수 있는 실수

서버 두 대가 정상으로 표시되더라도 ALB가 다른 대상 그룹을 보고 있다면 그 두 대에 요청이 가지 않는다. 그래서 [Terraform 테스트](../infra/tests/architecture.tftest.hcl)에 `listener_and_asg_share_target_group`을 추가했다.

1. 모의 계획에서 앱 대상 그룹 하나에만 가상의 ARN을 준다.
2. [ALB의 80번 리스너](../infra/edge.tf)가 기본 요청을 그 그룹으로 전달하는지 확인한다.
3. [Auto Scaling 그룹](../infra/main.tf)이 인스턴스를 등록하는 대상 그룹도 같은지 비교한다.

```bash
make infra-check
```

Terraform 1.12.2로 실행한다. 처음에는 공급자를 내려받을 네트워크가 필요하다. 여기서는 AWS 계정 없이 `fmt`, `init`, `validate`, `test`까지 실행한다. 테스트의 AWS 응답은 모의 데이터다.

## 실제 배포에서 더 볼 것

| 확인하려는 내용 | 판단 기준 | 이 결과만으로 알 수 없는 것 |
| --- | --- | --- |
| 요청이 실제 서버에 도착했나 | 첫 화면에 기대한 버전이 나오고 두 대상의 상태가 정상 | 한 번의 200 응답만으로는 양쪽 모두가 요청을 받았는지 모름 |
| 인스턴스가 교체됐나 | 기존 대상 하나가 사라지고 새로운 대상 하나가 정상으로 등록됨 | 대상 수가 다시 두 대가 되기까지의 정확한 교체 시간 |
| 사용자 요청이 계속 성공했나 | 관측 중 모든 응답 코드와 오류 시각을 기록 | 10초 간격 사이에 발생한 짧은 오류 |

4단계에서는 인스턴스 한 대를 직접 비정상으로 표시한다. 이 방법으로 확인할 수 있는 부분은 Auto Scaling이 이후에 어떻게 동작하는지까지다. 파일 손상을 ALB가 감지하는 과정은 별도 검증이 필요하다.

## 1. 계정과 비용 확인

개인 실습 전용 계정, 서울 리전, 별도의 로컬 작업 디렉터리에서 수행한다. AWS CLI v2와 Terraform 1.12.2, Python 3.9 이상, Bash, curl, Make, ShellCheck, systemd-analyze를 준비한다. `make ci`는 일반 사용자로 실행한다. 임시 자격 증명으로 로그인한 후 저장소 최상위에서 작업한다.

| 비용 항목 | 예상 자원 및 보존 조건 |
| --- | --- |
| EC2와 EBS | t3.micro 두 대와 gp3 루트 볼륨, 교체 중 세 번째 서버가 추가될 수 있음 |
| 인터넷 연결 ALB | 가동 시간, 처리 용량, 공인 IPv4와 전송량에 따른 비용 가능 |
| CloudWatch | 지표 경보 한 개 |
| NAT 게이트웨이 | 만들지 않음 |

[AWS 요금 계산기](https://calculator.aws/)에서 리전, 실습 시간과 계정별 혜택을 확인한다. 예산 알림은 자동 정지를 보장하지 않는다. 종료 시각을 정하고 아래 6단계까지 진행한다. 로컬 상태를 삭제하거나 작업 디렉터리를 잃으면 정리가 어려워진다.

```bash
export AWS_REGION=ap-northeast-2
aws sts get-caller-identity --query Account --output text
cp -n infra/terraform.tfvars.example infra/terraform.tfvars
```

`infra/terraform.tfvars`에 실습 계정의 12자리 ID와 테스트 PC의 실제 인터넷 출구 IPv4를 `/32` 형식으로 입력한다. 예제 주소로는 접속할 수 없다. VPN이나 공유기의 출구 주소가 바뀌면 변수도 갱신한다. 같은 계정에 이름이 겹치는 실습이 있으면 `name`도 변경한다.

배포 주체에는 VPC, EC2 시작 템플릿, ELBv2, Auto Scaling, CloudWatch에 대한 실습 범위의 생성·조회·변경·삭제 권한이 필요하다. 처음 사용하는 계정은 서비스 연결 역할 생성 권한도 확인한다. 이미 존재하는 조직 리소스나 운영용 상태 파일은 사용하지 않는다.

## 2. 계획 확인 및 배포

```bash
make ci
terraform -chdir=infra plan -out=lab.tfplan
terraform -chdir=infra show lab.tfplan
```

계정과 리전, 보안 그룹의 `/32`, 공개 ALB 한 개, EC2 목표 두 대, 서브넷 네 개, 기존 리소스의 변경·삭제 여부를 점검한다. 계획 파일에는 입력값과 배포 코드가 포함될 수 있다. 검토 후 아래 명령을 실행하면 별도 확인 없이 저장된 계획이 적용된다.

```bash
terraform -chdir=infra apply lab.tfplan
```

생성 시 ASG는 정상 대상 두 대를 기다린다. 대기 시간 초과가 발생해도 리소스가 남을 수 있다. 다시 배포하기 전에 5단계로 이동하고 실습을 마치면 반드시 6단계를 수행한다.

## 3. 기준선 기록

```bash
url=$(terraform -chdir=infra output -raw url)
tg=$(terraform -chdir=infra output -raw target_group_arn)
asg=$(terraform -chdir=infra output -raw asg_name)
alarm=$(terraform -chdir=infra output -raw alarm_name)

curl --fail --max-time 6 "$url/"
curl --fail --max-time 6 "$url/readyz"
aws elbv2 describe-target-health --target-group-arn "$tg" \
  --query 'TargetHealthDescriptions[].[Target.Id,TargetHealth.State,TargetHealth.Reason]' --output table
aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$asg" \
  --query 'AutoScalingGroups[0].Instances[].[InstanceId,AvailabilityZone,LifecycleState,HealthStatus]' --output table
aws cloudwatch describe-alarms --alarm-names "$alarm" \
  --query 'MetricAlarms[].[AlarmName,StateValue]' --output table
```

통과 기준은 `/`에서 배포 버전 반환, `/readyz`에서 200, 서로 다른 가용 영역의 인스턴스 두 대와 정상 대상 두 대다. 경보는 생성 직후 지표 부족으로 상태가 변할 수 있다.

각 서비스의 오류 출처를 확인할 때는 [기술지원 사례](support.md)를 참고한다. 실제 계정의 출력과 지표를 확인하는 명령은 읽기 전용인 `python3 -m scripts.support --live`다.

## 4. 선택 실험 · 인스턴스 한 대 교체 관찰

읽기 전용 [관측 스크립트](../scripts/observe.py)는 대상 그룹의 초기 두 ID를 메모리에만 두고 이후 대상 수와 HTTP 응답을 기록한다. 기본 설정은 10초 간격으로 61회이며 API 호출과 응답 시간에 따라 전체 시간은 길어진다. 실제 AWS 결과를 모으려면 이 단계를 직접 수행해야 한다.

```bash
mkdir -p private
python3 scripts/observe.py --interval 10 --samples 61 | tee private/aws-observation.csv
```

첫 행에서 `healthy=2`, `http_status=200`을 확인한다. 관측만 원하면 여기서 멈춰도 된다.

**아래 선택 동작은 인스턴스 한 대를 실제로 교체하며 해당 로컬 데이터를 잃게 된다.** 실습 전용 계정의 이 ASG에서만 진행한다. 다른 그룹이나 업무 서버에는 적용하지 않는다. 두 노드 중 한 대만 선택하고 정상 복귀 전에는 추가 장애를 만들지 않는다.

두 번째 터미널에서도 같은 계정과 리전을 확인한다. 변수에 방금 확인한 실습 인스턴스 하나의 ID를 직접 입력한다. 아래 명령은 멤버십을 확인하고 해당 한 대를 비정상으로 표시한다.

```bash
(
  set -euo pipefail
  export AWS_REGION=ap-northeast-2
  group=$(terraform -chdir=infra output -raw asg_name)
  target_group=$(terraform -chdir=infra output -raw target_group_arn)
  account=$(aws sts get-caller-identity --query Account --output text)
  [[ "$target_group" == "arn:aws:elasticloadbalancing:ap-northeast-2:$account:"* ]]
  read -rp '실습 인스턴스 ID 한 개 입력 > ' target
  [[ "$target" =~ ^i-[a-f0-9]{17}$ ]]
  actual=$(aws autoscaling describe-auto-scaling-instances --instance-ids "$target" \
    --query 'AutoScalingInstances[0].AutoScalingGroupName' --output text)
  [[ "$actual" == "$group" ]]
  ready=$(aws elbv2 describe-target-health --target-group-arn "$target_group" \
    --query 'TargetHealthDescriptions[?TargetHealth.State==`healthy`].Target.Id' --output text)
  [[ $(wc -w <<< "$ready") -eq 2 ]]
  grep -qwF -- "$target" <<< "$ready"
  aws autoscaling set-instance-health --instance-id "$target" \
    --health-status Unhealthy --should-respect-grace-period
)
```

이 실험은 [ASG에 비정상 상태를 직접 알려](https://docs.aws.amazon.com/cli/latest/reference/autoscaling/set-instance-health.html) 교체 경로를 확인한다. 로컬의 파일 손상부터 ALB 감지까지 전 과정을 AWS에서 재현했다는 근거로 사용할 수 없다. 초기 유예 기간이 지난 뒤 수행한다.

- `healthy=2`, `other=0`, `new_healthy=1`, `original_absent=1`과 HTTP 200이 연속 두 샘플에서 관찰되는지 확인한다. 실제 교체가 끝났는지 3단계 명령으로도 확인한다.
- `other`는 초기화, 등록 해제 진행 중, 비정상 등 모든 비정상·미확정 상태의 합이다. 새 대상이 정상이어도 기존 대상은 아직 등록 해제 중일 수 있다.
- `elapsed_s`는 관측 시작부터 경과한 시간이다. 장애 주입 시각은 별도로 기록한다. 10초 샘플 사이의 실패는 놓칠 수 있다. 관측값만으로 무중단을 단정하지 않는다.

## 5. 실패 시 판단

```bash
aws autoscaling describe-scaling-activities --auto-scaling-group-name "$asg" \
  --max-records 10 --query 'Activities[].[StatusCode,Description,StatusMessage]' --output table
aws autoscaling describe-instance-refreshes --auto-scaling-group-name "$asg" \
  --query 'InstanceRefreshes[].[Status,PercentageComplete,StatusReason]' --output table
```

생성이 중간에 실패해 출력값이 없으면 AWS 콘솔의 서울 리전에서 `Project` 태그와 `<name>-asg`, `<name>-tg` 이름으로 찾는다. `terraform -chdir=infra state list`도 확인한다.

| 관측 | 다음 확인 |
| --- | --- |
| 클라이언트 연결 시간 초과 | 현재 출구 IP와 허용 CIDR, 인터넷 게이트웨이, 퍼블릭 라우팅 |
| `Target.Timeout` | ALB 송신과 EC2 수신 8080 규칙, 부팅 스크립트, 서비스 포트 |
| `Target.ResponseCodeMismatch` | 검사 경로, 응답 코드, 패키지 무결성 검사 결과 |
| 반복 교체 또는 시작 실패 | 활동 내역, AMI, 인스턴스 할당량, 서비스 연결 역할, 부팅 로그 |
| 모든 대상 비정상 | 새 배포를 멈추고 마지막 정상 커밋과 AMI로 복귀할 계획 검토 |

ASG의 순차 교체는 Terraform 명령이 끝난 뒤에도 진행될 수 있다. 새 버전을 배포한 뒤에는 새로 고침 상태와 대상 수를 함께 확인한다.

## 6. 종료 및 잔여 리소스 점검

```bash
aws sts get-caller-identity --query Account --output text
terraform -chdir=infra plan -destroy
terraform -chdir=infra destroy
terraform -chdir=infra state list
```

계정과 삭제 대상이 이 실습에 속하는지 확인한 다음에만 삭제를 승인한다. 상태 목록에 관리 리소스가 남지 않고 콘솔에서 같은 프로젝트의 ASG, 인스턴스, EBS 볼륨, ALB, 대상 그룹, 경보, VPC가 정리됐는지 확인한다. 실패하면 상태 파일을 유지한 채 의존성과 남은 리소스를 조사한다. Git에는 상태, 계획, 계정 정보, 원본 CLI 출력과 인증 정보를 올리지 않는다.
