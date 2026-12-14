variable "region" {
  description = "AWS Region. Only the Seoul lab topology is configured."
  type        = string
  default     = "ap-northeast-2"
  validation {
    condition     = var.region == "ap-northeast-2"
    error_message = "This lab is scoped to ap-northeast-2."
  }
}

variable "account_id" {
  description = "Only this AWS account may be used."
  type        = string
  validation {
    condition     = can(regex("^[0-9]{12}$", var.account_id))
    error_message = "Provide a 12-digit AWS account ID."
  }
}

variable "client_cidr" {
  description = "Public IPv4 of the test client, with /32. Only synthetic HTTP responses are served."
  type        = string
  validation {
    condition     = can(cidrnetmask(var.client_cidr)) && endswith(var.client_cidr, "/32") && var.client_cidr != "0.0.0.0/32"
    error_message = "Provide exactly one client IPv4 address in /32 notation."
  }
}

variable "name" {
  type    = string
  default = "recovery-lab"
  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{1,16}[a-z0-9]$", var.name)) && !startswith(var.name, "internal-")
    error_message = "Use 3-18 lowercase letters, digits or hyphens. Start with a letter, end with a letter or digit, and avoid internal-."
  }
}
