locals {
  port     = 8080
  capacity = 2
}

module "network" {
  source = "./modules/network"
  name   = var.name
  zones  = ["${var.region}a", "${var.region}c"]
}

module "bootstrap" {
  source     = "./modules/bootstrap"
  source_dir = "${path.module}/../linux"
}

# Local bootstrap needs no package mirror, credentials, or network API.
data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]
  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-kernel-6.1-x86_64"]
  }
  filter {
    name   = "state"
    values = ["available"]
  }
  filter {
    name   = "root-device-type"
    values = ["ebs"]
  }
}

resource "aws_launch_template" "app" {
  name_prefix            = "${var.name}-"
  image_id               = data.aws_ami.al2023.id
  instance_type          = "t3.micro"
  user_data              = module.bootstrap.user_data
  vpc_security_group_ids = [aws_security_group.app.id]

  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  block_device_mappings {
    device_name = "/dev/xvda"
    ebs {
      volume_type           = "gp3"
      encrypted             = true
      delete_on_termination = true
    }
  }

  credit_specification {
    cpu_credits = "standard"
  }

  tag_specifications {
    resource_type = "volume"
    tags          = { Project = var.name }
  }
}

resource "aws_autoscaling_group" "app" {
  name                      = "${var.name}-asg"
  min_size                  = local.capacity
  desired_capacity          = local.capacity
  max_size                  = local.capacity + 1
  vpc_zone_identifier       = module.network.app_ids
  target_group_arns         = [aws_lb_target_group.app.arn]
  health_check_type         = "ELB"
  health_check_grace_period = 180
  min_elb_capacity          = local.capacity
  wait_for_capacity_timeout = "12m"

  launch_template {
    id      = aws_launch_template.app.id
    version = tostring(aws_launch_template.app.latest_version)
  }

  instance_refresh {
    strategy = "Rolling"
    preferences {
      min_healthy_percentage = 100
      max_healthy_percentage = 150
      instance_warmup        = 90
      skip_matching          = true
      auto_rollback          = true
    }
  }

  tag {
    key                 = "Name"
    value               = "${var.name}-app"
    propagate_at_launch = true
  }

  tag {
    key                 = "Project"
    value               = var.name
    propagate_at_launch = true
  }

  depends_on = [aws_lb_listener.http, aws_vpc_security_group_ingress_rule.from_edge, aws_vpc_security_group_egress_rule.to_app]
}
