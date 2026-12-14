output "url" {
  value = "http://${aws_lb.edge.dns_name}"
}

output "asg_name" {
  value = aws_autoscaling_group.app.name
}

output "target_group_arn" {
  value = aws_lb_target_group.app.arn
}

output "alarm_name" {
  value = aws_cloudwatch_metric_alarm.capacity.alarm_name
}

output "ami_id" {
  value = data.aws_ami.al2023.id
}

output "release_sha256" {
  value = module.bootstrap.release_hash
}

output "alb_dimension" {
  description = "CloudWatch LoadBalancer dimension for read-only incident checks"
  value       = aws_lb.edge.arn_suffix
}
