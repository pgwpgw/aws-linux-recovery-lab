# 서버를 고칠지 새로 띄울지

[프로젝트 개요](../README.md) · [운영 절차](aws-runbook.md)

[로컬 실험](incident.md)에서는 A의 파일을 직접 복원했다. AWS에서는 인스턴스에 접속할 수 있는 관리 경로를 두지 않았다. 문제가 생긴 서버를 빼고 같은 시작 템플릿으로 한 대를 새로 만들도록 했다. 인스턴스에 별도로 보존할 데이터가 없어서 가능한 선택이다.

![네트워크와 감시 범위](../assets/architecture.svg)

## 서버를 바꾸기 전 확인할 값

| 계층 | 관측하는 대상 | 조치와 한계 |
| --- | --- | --- |
| systemd | 프로세스의 비정상 종료 | 2초 후 재시작한다. 시작 횟수를 60초에 5회로 제한한다. 응답 본문의 오류는 직접 감지하지 못한다. |
| ALB | `/readyz`의 HTTP 200 | 10초 간격, 시간 제한 4초로 검사한다. 정상 등록 이후 연속 2회 실패하면 제외하고 연속 2회 성공하면 복귀시킨다. |
| Auto Scaling | EC2 상태와 ELB의 대상 상태 | `ELB` 상태 확인을 활성화했다. `InService` 진입 이후 180초 유예 기간을 두어 부팅 중의 실패로 인한 조기 교체를 줄인다. |
| CloudWatch | 정상 대상 수 감소 | `HealthyHostCount`의 1분 최솟값이 2 미만인 기간이 연속 2회면 경보 조건을 충족한다. 누락 데이터는 위반으로 처리한다. |

로컬과 AWS에서 공통으로 적용한 조건은 검사 경로, 성공 코드, 연속 실패·성공 횟수다. 검사 간격은 로컬에서 0.5초, AWS에서 10초로 설정했다. 장애 범위에도 차이가 있다. 두 인스턴스에 잘못된 릴리스를 동시에 배포하면 ALB는 비정상인 대상에도 요청을 보낼 수 있다. 이 경우 같은 이미지로 반복 교체해도 문제가 남는다. 이전 배포 파일과 해당 AMI를 먼저 확인해야 한다.

신규 대상이 처음 등록될 때는 최초 검사 성공으로 정상 판정될 수 있다. 정상에서 비정상으로 전환되는 두 번의 검사 주기로 전체 복구 시간을 단정할 수 없다. 요청이 검사 시점 사이에 발생할 수 있고 인스턴스 프로비저닝 시간과 등록 지연도 별도로 존재한다.

경보에는 SNS 통지나 교체 작업을 연결하지 않았다. 생성 직후와 지표 누락 때도 경보가 나타날 수 있으므로 상태 사유와 함께 판단한다. 교체의 근거는 ASG에 연결한 ELB 상태 확인이다.

## 서버 두 대를 어디에 두나

| 서브넷 | ap-northeast-2a | ap-northeast-2c | 외부 경로 |
| --- | --- | --- | --- |
| ALB | `10.42.0.0/24` | `10.42.1.0/24` | 인터넷 게이트웨이로 기본 경로 |
| EC2 | `10.42.10.0/24` | `10.42.11.0/24` | VPC 내부 경로만 유지 |

로드 밸런서만 테스트 클라이언트의 공인 IPv4 한 개에서 80번 포트를 받는다. EC2에는 공인 IP를 자동 할당하지 않는다. 앱 보안 그룹은 ALB 보안 그룹에서 오는 TCP 8080만 허용한다. 상태를 추적하는 보안 그룹이므로 응답을 위해 별도 아웃바운드 규칙을 추가할 필요가 없다.

단일 ASG가 두 서브넷을 사용한다. 정상 목표는 두 대이며 가용 영역별 실제 배치는 배포 후 확인한다. 최대 세 대 설정은 순차 배포 여유분이다. 부하 기반 확장 정책은 없다. 한 영역이 중단되면 남은 한 대가 요청을 감당할 수 있는지 별도 부하 시험을 거쳐야 한다.

## NAT 없이 부팅하기

Amazon Linux 2023의 기본 Python 3와 표준 라이브러리를 사용한다. Terraform이 서버 코드, systemd 유닛, 복구 도구와 기준 파일을 EC2 사용자 데이터로 묶는다. 부팅 시 외부 저장소에 접근하지 않는다. 템플릿이 원시 데이터 16 KiB를 초과하면 모듈 검사가 실패한다.

이 구성에는 NAT 게이트웨이 비용이 없고, 일반적인 외부 패키지 설치나 관리형 원격 셸도 없다. AMI 조회는 Terraform 실행 환경이 수행한다. EC2에는 IAM 인스턴스 프로필을 부여하지 않았다. 운영 환경에서 패키지가 커지면 검증된 AMI를 미리 만들고, 필요에 따라 Systems Manager 및 로그 수집용 VPC 엔드포인트와 최소 권한 역할을 추가하는 편이 적합하다.

호스트 격리는 systemd의 동적 사용자와 읽기 전용 시스템 경로에 의존한다. EBS 루트 디스크를 암호화하고 IMDSv2를 요구한다. SSH 키, 개인 데이터, 비밀값은 사용자 데이터와 저장소에 넣지 않는다.

## 파일 하나를 바꿔 본 결과

이전 코드는 배포할 파일로 해시를 계산해 같은 파일과 대조했다. 빈 파일에도 정상적인 해시가 생겼다. 지금은 [부팅 모듈](../infra/modules/bootstrap/main.tf)에서 버전 문자열과 [검토 기준값](../linux/release.sha256)을 같이 확인한다. 올바른 형식이지만 기준값에 없는 `release-1.0.1`도 별도 테스트에서 거부됐다. 내용과 기준값을 함께 고치면 통과하므로 코드 검토 과정은 여전히 필요하다.

## 변경과 되돌리기

- 접속 가능한 계정 ID와 소스 CIDR을 필수 입력으로 받는다. `.terraform.lock.hcl`을 추적해 AWS 공급자 버전과 체크섬을 공유한다. `terraform.tfvars`, 계획 파일과 상태 파일은 제외한다.
- 최신 조건 일치 AMI를 매번 조회하므로 코드가 같아도 다음 계획에서 이미지가 달라질 수 있다. 실제 사용한 AMI ID와 커밋을 비공개로 기록한다. 반복 가능한 운영 배포에는 검증한 AMI ID를 명시적으로 고정한다.
- 부팅 파일이 바뀌면 시작 템플릿 버전도 달라진다. ASG는 숫자 버전을 참조하고 새 버전으로 순차 교체한다. 정상 비율 100~150%를 설정해 목표 두 대 기준으로 한 대를 먼저 추가할 여유를 뒀다. 추가 용량과 할당량은 별도 조건이다.
- 교체 실패 시 ASG 자동 롤백을 설정했다. 되돌림 이후 Git의 배포 파일과 Terraform의 다음 계획도 검토한다. 잘못된 버전이 여전히 코드에 남아 있으면 다시 배포될 수 있다.
- 서비스는 무상태이며 루트 볼륨은 종료 시 삭제된다. 데이터베이스 복구, 리전 전체 장애 대응, 무중단 보장은 범위 밖이다. 서버별 로그도 교체 후에는 사라질 수 있다.

## 운영 전 보완할 점

테스트용 HTTP와 Python 표준 서버는 합성 데이터 실험에만 사용한다. 사용자 트래픽을 처리하기 전에는 도메인과 ACM 인증서 기반 HTTPS, 운영용 웹 서버, 중앙 로그, 통지, 독립된 관측 지점, 부하 및 롤백 검증이 필요하다. 여러 사람이 배포할 때는 암호화와 버전 관리를 적용한 별도 S3 백엔드에 상태를 저장하고 `use_lockfile = true`로 잠금을 사용한다.

## 근거 문서

- AWS의 [ALB 상태 확인과 전체 장애 시 동작](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html), [ASG 상태 확인](https://docs.aws.amazon.com/autoscaling/ec2/userguide/health-checks-overview.html), [유예 기간](https://docs.aws.amazon.com/autoscaling/ec2/userguide/health-check-grace-period.html)
- AWS의 [인스턴스 새로 고침](https://docs.aws.amazon.com/autoscaling/ec2/userguide/instance-refresh-overview.html), [CloudWatch ALB 지표](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-cloudwatch-metrics.html), [보안 그룹의 연결 추적](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/security-group-connection-tracking.html)
- AWS의 [EC2 사용자 데이터](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/user-data.html), [Amazon Linux 2023의 Python](https://docs.aws.amazon.com/linux/al2023/ug/python.html)
- HashiCorp의 [테스트용 모의 공급자](https://developer.hashicorp.com/terraform/language/tests/mocking), [S3 상태 백엔드와 잠금](https://developer.hashicorp.com/terraform/language/backend/s3)
