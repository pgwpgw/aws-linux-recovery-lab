mock_provider "aws" {
  mock_data "aws_ami" {
    defaults = { id = "ami-0123456789abcdef0" }
  }
}

variables {
  account_id  = "123456789012"
  client_cidr = "203.0.113.10/32"
}

run "capacity_and_check" {
  command = plan

  assert {
    condition     = aws_autoscaling_group.app.desired_capacity == 2 && aws_autoscaling_group.app.min_size == 2 && aws_autoscaling_group.app.max_size == 3 && aws_autoscaling_group.app.health_check_type == "ELB"
    error_message = "Two instances and one surge slot are required, with ELB health enabled."
  }

  assert {
    condition     = aws_lb_target_group.app.health_check[0].path == "/readyz" && aws_lb_target_group.app.health_check[0].matcher == "200" && aws_lb_target_group.app.health_check[0].unhealthy_threshold == 2 && aws_lb_target_group.app.health_check[0].healthy_threshold == 2
    error_message = "Keep the AWS readiness policy aligned with the local experiment."
  }

  assert {
    condition     = aws_cloudwatch_metric_alarm.capacity.threshold == aws_autoscaling_group.app.desired_capacity && aws_cloudwatch_metric_alarm.capacity.metric_name == "HealthyHostCount"
    error_message = "The alarm must track the target group capacity."
  }
}

run "host_and_ingress" {
  command = plan

  assert {
    condition     = aws_launch_template.app.metadata_options[0].http_tokens == "required" && one(aws_launch_template.app.block_device_mappings).ebs[0].encrypted
    error_message = "Require IMDSv2 and encrypted EBS."
  }

  assert {
    condition     = aws_vpc_security_group_ingress_rule.client.cidr_ipv4 == var.client_cidr && aws_vpc_security_group_ingress_rule.client.from_port == 80 && aws_vpc_security_group_ingress_rule.client.to_port == 80 && aws_vpc_security_group_ingress_rule.from_edge.from_port == 8080 && aws_vpc_security_group_ingress_rule.from_edge.to_port == 8080
    error_message = "Expose only the selected client and the expected application port."
  }

  assert {
    condition     = length(module.network.app_ids) == 2 && length(module.network.edge_ids) == 2
    error_message = "The network must have two subnets of each kind."
  }
}

run "reject_broad_access" {
  command = plan
  variables {
    client_cidr = "0.0.0.0/0"
  }
  expect_failures = [var.client_cidr]
}

run "reject_invalid_account" {
  command = plan
  variables {
    account_id = "sandbox"
  }
  expect_failures = [var.account_id]
}

run "network_isolation" {
  command = plan
  module {
    source = "./modules/network"
  }
  variables {
    name  = "test-lab"
    zones = ["ap-northeast-2a", "ap-northeast-2c"]
  }

  assert {
    condition     = length(aws_route_table.isolated.route) == 0 && alltrue([for subnet in aws_subnet.private : !subnet.map_public_ip_on_launch])
    error_message = "App subnets must have no default route or automatic public addresses."
  }

  assert {
    condition     = length(distinct([for subnet in aws_subnet.private : subnet.availability_zone])) == 2 && length(distinct(concat([for subnet in aws_subnet.private : subnet.cidr_block], [for subnet in aws_subnet.public : subnet.cidr_block]))) == 4
    error_message = "Spread the app across two zones, with four distinct /24 subnets."
  }
}

run "listener_and_asg_share_target_group" {
  command = plan

  # Give only this target group a known ARN before an actual deployment.
  override_resource {
    target          = aws_lb_target_group.app
    override_during = plan
    values = {
      arn = "arn:aws:elasticloadbalancing:ap-northeast-2:123456789012:targetgroup/lab/0123456789abcdef"
    }
  }

  assert {
    condition = (
      one(aws_lb_listener.http.default_action).type == "forward" &&
      one(aws_lb_listener.http.default_action).target_group_arn == aws_lb_target_group.app.arn &&
      one(aws_autoscaling_group.app.target_group_arns) == aws_lb_target_group.app.arn
    )
    error_message = "The HTTP listener must forward to the same target group that the ASG registers instances in."
  }
}
