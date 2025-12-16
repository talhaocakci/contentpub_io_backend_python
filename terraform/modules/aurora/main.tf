# Aurora Serverless v2 PostgreSQL Module

# Note: The RDS service-linked role (AWSServiceRoleForRDS) is created automatically
# by AWS when you first create an RDS resource. If you need to create it manually,
# uncomment the resource below. If it already exists, the terraform apply will fail
# with "Service role name AWSServiceRoleForRDS has been taken" - this is safe to ignore.

# Random password for database
resource "random_password" "master_password" {
  length           = 32
  special          = true
  override_special = "!#$%&*()-_=+[]{}<>:?"

  lifecycle {
    ignore_changes = all  # Never regenerate password after initial creation
  }
}

# Store credentials in Secrets Manager
resource "aws_secretsmanager_secret" "db_credentials" {
  name_prefix = "${var.cluster_name}-db-credentials-"
  description = "Database credentials for ${var.cluster_name}"

  tags = var.tags
}

resource "aws_secretsmanager_secret_version" "db_credentials" {
  secret_id = aws_secretsmanager_secret.db_credentials.id
  secret_string = jsonencode({
    username = var.master_username
    password = random_password.master_password.result
    host     = aws_rds_cluster.main.endpoint
    port     = aws_rds_cluster.main.port
    dbname   = var.database_name
    engine   = "postgresql"
  })
}

# DB Subnet Group
resource "aws_db_subnet_group" "main" {
  name_prefix = "${var.cluster_name}-"
  subnet_ids  = var.subnet_ids
  description = "Subnet group for ${var.cluster_name}"

  tags = merge(var.tags, {
    Name = "${var.cluster_name}-subnet-group"
  })
}

# Security Group for Aurora
resource "aws_security_group" "aurora" {
  name_prefix = "${var.cluster_name}-aurora-"
  vpc_id      = var.vpc_id
  description = "Security group for Aurora cluster ${var.cluster_name}"

  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = var.allowed_security_groups
    description     = "PostgreSQL from allowed security groups"
  }

  ingress {
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = var.allowed_cidr_blocks
    description = "PostgreSQL from allowed CIDR blocks"
  }

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = merge(var.tags, {
    Name = "${var.cluster_name}-aurora-sg"
  })

  lifecycle {
    create_before_destroy = true
  }
}

# Aurora Cluster Parameter Group
resource "aws_rds_cluster_parameter_group" "main" {
  name_prefix = "${var.cluster_name}-"
  family      = "aurora-postgresql15"
  description = "Cluster parameter group for ${var.cluster_name}"

  parameter {
    name  = "log_statement"
    value = "all"
  }

  parameter {
    name  = "log_min_duration_statement"
    value = "1000" # Log queries taking more than 1 second
  }

  tags = var.tags

  lifecycle {
    create_before_destroy = true
  }
}

# Aurora DB Parameter Group
resource "aws_db_parameter_group" "main" {
  name_prefix = "${var.cluster_name}-"
  family      = "aurora-postgresql15"
  description = "DB parameter group for ${var.cluster_name}"

  tags = var.tags

  lifecycle {
    create_before_destroy = true
  }
}

# Aurora Serverless v2 Cluster
resource "aws_rds_cluster" "main" {
  cluster_identifier = var.cluster_name
  engine             = "aurora-postgresql"
  engine_mode        = "provisioned"
  engine_version     = var.engine_version
  database_name      = var.database_name
  master_username    = var.master_username
  master_password    = random_password.master_password.result

  db_subnet_group_name            = aws_db_subnet_group.main.name
  vpc_security_group_ids          = [aws_security_group.aurora.id]
  db_cluster_parameter_group_name = aws_rds_cluster_parameter_group.main.name

  storage_encrypted = true
  kms_key_id        = var.kms_key_id

  backup_retention_period   = var.backup_retention_period
  preferred_backup_window   = var.preferred_backup_window
  preferred_maintenance_window = var.preferred_maintenance_window
  
  deletion_protection = var.deletion_protection
  skip_final_snapshot = var.skip_final_snapshot
  final_snapshot_identifier = var.skip_final_snapshot ? null : "${var.cluster_name}-final-snapshot"

  serverlessv2_scaling_configuration {
    min_capacity = var.min_capacity
    max_capacity = var.max_capacity
  }

  enabled_cloudwatch_logs_exports = ["postgresql"]

  # Enable Data API for Query Editor access
  enable_http_endpoint = true

  tags = var.tags

  lifecycle {
    prevent_destroy = true  # Prevent accidental database deletion
    ignore_changes = [
      master_password,      # Don't trigger updates from password changes
      availability_zones,   # Can cause recreation if AZs change
    ]
  }
}

# Aurora Serverless v2 Instance
resource "aws_rds_cluster_instance" "main" {
  count = var.instance_count

  identifier         = "${var.cluster_name}-instance-${count.index + 1}"
  cluster_identifier = aws_rds_cluster.main.id
  instance_class     = "db.serverless"
  engine             = aws_rds_cluster.main.engine
  engine_version     = aws_rds_cluster.main.engine_version

  db_parameter_group_name = aws_db_parameter_group.main.name

  publicly_accessible = false

  performance_insights_enabled = var.performance_insights_enabled

  tags = merge(var.tags, {
    Name = "${var.cluster_name}-instance-${count.index + 1}"
  })

  lifecycle {
    prevent_destroy = true  # Prevent accidental instance deletion
  }
}

# IAM Role for RDS Proxy
resource "aws_iam_role" "rds_proxy" {
  count = var.create_rds_proxy ? 1 : 0

  name_prefix = "${var.cluster_name}-rds-proxy-"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Action = "sts:AssumeRole"
        Effect = "Allow"
        Principal = {
          Service = "rds.amazonaws.com"
        }
      }
    ]
  })

  tags = var.tags
}

resource "aws_iam_role_policy" "rds_proxy" {
  count = var.create_rds_proxy ? 1 : 0

  name = "${var.cluster_name}-rds-proxy-policy"
  role = aws_iam_role.rds_proxy[0].id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Effect = "Allow"
        Action = [
          "secretsmanager:GetSecretValue"
        ]
        Resource = aws_secretsmanager_secret.db_credentials.arn
      },
      {
        Effect = "Allow"
        Action = [
          "kms:Decrypt"
        ]
        Resource = "*"
        Condition = {
          StringEquals = {
            "kms:ViaService" = "secretsmanager.${var.region}.amazonaws.com"
          }
        }
      }
    ]
  })
}

# Security Group for RDS Proxy
resource "aws_security_group" "rds_proxy" {
  count = var.create_rds_proxy ? 1 : 0

  name_prefix = "${var.cluster_name}-rds-proxy-"
  vpc_id      = var.vpc_id
  description = "Security group for RDS Proxy ${var.cluster_name}"

  ingress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = var.lambda_security_groups
    description     = "PostgreSQL from Lambda"
  }

  egress {
    from_port       = 5432
    to_port         = 5432
    protocol        = "tcp"
    security_groups = [aws_security_group.aurora.id]
    description     = "PostgreSQL to Aurora"
  }

  tags = merge(var.tags, {
    Name = "${var.cluster_name}-rds-proxy-sg"
  })

  lifecycle {
    create_before_destroy = true
  }
}

# Allow RDS Proxy to connect to Aurora
resource "aws_security_group_rule" "aurora_from_proxy" {
  count = var.create_rds_proxy ? 1 : 0

  type                     = "ingress"
  from_port                = 5432
  to_port                  = 5432
  protocol                 = "tcp"
  source_security_group_id = aws_security_group.rds_proxy[0].id
  security_group_id        = aws_security_group.aurora.id
  description              = "PostgreSQL from RDS Proxy"
}

# RDS Proxy
resource "aws_db_proxy" "main" {
  count = var.create_rds_proxy ? 1 : 0

  name                   = "${var.cluster_name}-proxy"
  debug_logging          = var.proxy_debug_logging
  engine_family          = "POSTGRESQL"
  idle_client_timeout    = var.proxy_idle_timeout
  require_tls            = true
  role_arn               = aws_iam_role.rds_proxy[0].arn
  vpc_security_group_ids = [aws_security_group.rds_proxy[0].id]
  vpc_subnet_ids         = var.subnet_ids

  auth {
    auth_scheme               = "SECRETS"
    iam_auth                  = "DISABLED"
    secret_arn                = aws_secretsmanager_secret.db_credentials.arn
    client_password_auth_type = "POSTGRES_SCRAM_SHA_256"
  }

  tags = var.tags

  depends_on = [
    aws_rds_cluster_instance.main
  ]
}

# RDS Proxy Default Target Group
resource "aws_db_proxy_default_target_group" "main" {
  count = var.create_rds_proxy ? 1 : 0

  db_proxy_name = aws_db_proxy.main[0].name

  connection_pool_config {
    connection_borrow_timeout    = 120  # Time to wait for connection from pool
    init_query                   = ""   # No custom init query
    max_connections_percent      = 100  # Use 100% of max connections
    max_idle_connections_percent = 50   # Keep 50% connections idle for reuse
    session_pinning_filters      = []   # Don't pin sessions (allow multiplexing)
  }
}

# RDS Proxy Target
resource "aws_db_proxy_target" "main" {
  count = var.create_rds_proxy ? 1 : 0

  db_proxy_name          = aws_db_proxy.main[0].name
  target_group_name      = aws_db_proxy_default_target_group.main[0].name
  db_cluster_identifier  = aws_rds_cluster.main.id
}

