variables {
  source_dir = "../../../linux"
}

run "cloud_init_shell" {
  command = plan
  assert {
    condition     = startswith(base64decode(output.user_data), "#!/usr/bin/env bash\nset -euo pipefail")
    error_message = "EC2 must recognize the shell script and stop on failure."
  }
  assert {
    condition     = strcontains(base64decode(output.user_data), "systemctl restart recovery.service")
    error_message = "The boot script must start the unit."
  }
}

run "release_integrity" {
  command = plan
  assert {
    condition     = output.release_hash == filesha256("../../../linux/release.txt") && strcontains(base64decode(output.user_data), output.release_hash)
    error_message = "The readiness digest must correspond to the packaged release."
  }
}
