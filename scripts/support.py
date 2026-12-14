"""AWS triage. No arguments use fixtures. --live performs read-only queries."""
import argparse
from collections import Counter
from datetime import datetime, timedelta, timezone
import json

from scripts.observe import ROOT, command

LB = "HTTPCode_ELB_503_Count"
TG = "HTTPCode_Target_5XX_Count"


def total(metric):
    points = metric["Datapoints"]
    return int(sum(p["Sum"] for p in points)) if points else None


def analyze(data):
    results = []
    health = [t["TargetHealth"] for t in data["health"]["TargetHealthDescriptions"]]
    reasons = Counter(t.get("Reason") for t in health if t.get("Reason"))
    lb, tg = total(data[LB]), total(data[TG])
    results.append(f"현재 정상 대상 {sum(t['State']=='healthy' for t in health)}/{len(health)}")
    results.append(f"ALB 503 {lb if lb is not None else '자료 없음'} / 대상 5xx {tg if tg is not None else '자료 없음'}")
    if lb:
        results.append("ALB가 503을 반환함. 리스너 규칙과 대상 등록 상태부터 확인")
    if tg:
        results.append("대상 서버가 5xx를 반환함. 정확한 상태 코드는 요청 로그에서 확인")
    if not health:
        results.append("현재 등록된 대상이 없음. 대상 그룹과 ASG 연결 및 등록 이력 확인")
    if reasons["Target.ResponseCodeMismatch"]:
        results.append("Target.ResponseCodeMismatch 발생. 검사 경로와 실제 응답 코드 확인")
    if reasons["Target.Timeout"]:
        results.append("Target.Timeout 발생. 검사 포트, 보안 그룹, 앱 응답 지연 확인")
    if lb is None and tg is None:
        results.append("두 지표가 모두 비어 있음. 조회 시간과 지표 범위를 확인하고 원인 판단 보류")
    return results


def collect():
    outputs = command("terraform", "-chdir=infra", "output", "-json")
    arn = outputs["target_group_arn"]["value"]
    lb = outputs["alb_dimension"]["value"]
    tg = arn.split(":", 5)[5]
    flags = ["--region", "ap-northeast-2", "--output", "json", "--no-cli-pager"]
    result = {"health": command("aws", "elbv2", "describe-target-health",
                                "--target-group-arn", arn, *flags)}
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    start = end - timedelta(minutes=15)
    print(f"지표 집계 구간 UTC {start.isoformat()} ~ {end.isoformat()} / 대상 상태는 현재 값")
    for metric in (LB, TG):
        dimensions = [f"Name=LoadBalancer,Value={lb}"]
        if metric == TG:
            dimensions.append(f"Name=TargetGroup,Value={tg}")
        result[metric] = command("aws", "cloudwatch", "get-metric-statistics",
            "--namespace", "AWS/ApplicationELB", "--metric-name", metric,
            "--start-time", start.isoformat(), "--end-time", end.isoformat(),
            "--period", "60", "--statistics", "Sum", "--dimensions", *dimensions, *flags)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if args.live:
        cases = {"실습 계정 조회": collect()}
    else:
        print("교육용 가상 입력 / AWS 접속 없음")
        cases = json.loads((ROOT / "lab/support-cases.json").read_text())
    for name, data in cases.items():
        print(f"\n[{name}]")
        print("\n".join(analyze(data)))
