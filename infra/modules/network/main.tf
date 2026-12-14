variable "name" {
  type = string
}

variable "zones" {
  type = list(string)
  validation {
    condition     = length(distinct(var.zones)) == 2 && length(var.zones) == 2
    error_message = "Choose two different availability zones."
  }
}

locals {
  zones = { for i, zone in var.zones : tostring(i) => zone }
}

resource "aws_vpc" "lab" {
  cidr_block           = "10.42.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true
  tags                 = { Name = var.name }
}

resource "aws_internet_gateway" "edge" {
  vpc_id = aws_vpc.lab.id
  tags   = { Name = "${var.name}-edge" }
}

resource "aws_subnet" "public" {
  for_each                = local.zones
  vpc_id                  = aws_vpc.lab.id
  availability_zone       = each.value
  cidr_block              = cidrsubnet(aws_vpc.lab.cidr_block, 8, tonumber(each.key))
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-edge-${each.value}" }
}

resource "aws_subnet" "private" {
  for_each                = local.zones
  vpc_id                  = aws_vpc.lab.id
  availability_zone       = each.value
  cidr_block              = cidrsubnet(aws_vpc.lab.cidr_block, 8, 10 + tonumber(each.key))
  map_public_ip_on_launch = false
  tags                    = { Name = "${var.name}-app-${each.value}" }
}

resource "aws_route_table" "edge" {
  vpc_id = aws_vpc.lab.id
  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.edge.id
  }
  tags = { Name = "${var.name}-public" }
}

resource "aws_route_table_association" "edge" {
  for_each       = aws_subnet.public
  subnet_id      = each.value.id
  route_table_id = aws_route_table.edge.id
}

# Explicitly keep app subnets independent of the main route table.
resource "aws_route_table" "isolated" {
  vpc_id = aws_vpc.lab.id
  route  = []
  tags   = { Name = "${var.name}-isolated" }
}

resource "aws_route_table_association" "app" {
  for_each       = aws_subnet.private
  subnet_id      = each.value.id
  route_table_id = aws_route_table.isolated.id
}

output "vpc_id" {
  value = aws_vpc.lab.id
}

output "edge_ids" {
  value      = [for subnet in aws_subnet.public : subnet.id]
  depends_on = [aws_route_table_association.edge]
}

output "app_ids" {
  value      = [for subnet in aws_subnet.private : subnet.id]
  depends_on = [aws_route_table_association.app]
}
