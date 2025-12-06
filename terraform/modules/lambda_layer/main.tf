# Lambda Layer Module

resource "aws_lambda_layer_version" "layer" {
  filename            = var.source_path
  layer_name          = var.layer_name
  description         = var.description
  compatible_runtimes = var.compatible_runtimes
  source_code_hash    = filebase64sha256(var.source_path)

  lifecycle {
    create_before_destroy = true
  }
}

