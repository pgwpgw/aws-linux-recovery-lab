# The bundle contains only public application code, never credentials.
variable "source_dir" {
  type = string
}

locals {
  release = "${var.source_dir}/release.txt"
  pinned  = trimspace(file("${var.source_dir}/release.sha256"))
  script = templatefile("${path.module}/install.sh.tftpl", {
    app      = filebase64("${var.source_dir}/server.py")
    unit     = filebase64("${var.source_dir}/recovery.service")
    restore  = filebase64("${var.source_dir}/restore.sh")
    baseline = filebase64(local.release)
    digest   = local.pinned
  })
}

output "user_data" {
  value = base64encode(local.script)

  precondition {
    condition     = can(regex("^release-[0-9]+[.][0-9]+[.][0-9]+\n?$", file(local.release)))
    error_message = "Expected release-X.Y.Z in release.txt (optional final LF)."
  }

  precondition {
    condition     = filesha256(local.release) == local.pinned
    error_message = "Release digest differs from the reviewed release.sha256."
  }

  precondition {
    # This template is ASCII-only. Every embedded file is base64 encoded.
    condition     = can(regex("^[\\x00-\\x7F]*$", local.script)) && length(local.script) <= 16384
    error_message = "Raw EC2 user data must be ASCII and at most 16 KiB."
  }
}

output "release_hash" {
  value = filesha256(local.release)
}
