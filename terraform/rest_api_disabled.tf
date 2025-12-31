# REST API Gateway (disabled - moved from main.tf)
# module "api_gateway_rest" {
#   source = "./modules/api_gateway_rest"
#
#   api_name        = "${var.api_name}-rest"
#   api_description = "REST API for ${var.project_name}"
#   stage_name      = var.api_stage_name
#
#   # Simple routes
#   lambda_integrations = {
#     "checkout" = {
#       http_method          = "POST"
#       resource_path        = "checkout"
#       lambda_invoke_arn    = module.checkout_lambda.invoke_arn
#       lambda_function_name = module.checkout_lambda.function_name
#       require_auth         = true
#     }
#     "stripe-webhook" = {
#       http_method          = "POST"
#       resource_path        = "stripe-webhook"
#       lambda_invoke_arn    = module.stripe_webhook_lambda.invoke_arn
#       lambda_function_name = module.stripe_webhook_lambda.function_name
#       require_auth         = false
#     }
#   }
#
#   # Public CRUD routes - GET operations only (list and get by ID)
#   crud_routes = {
#     "signed-url" = {
#       resource_path        = "signed-url"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.signed_url_lambda.invoke_arn
#       lambda_function_name = module.signed_url_lambda.function_name
#       has_id_param         = false
#       list_requires_auth   = true
#       read_requires_auth   = true
#       write_requires_auth  = true
#     }
#     "products" = {
#       resource_path        = "products"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.products_lambda.invoke_arn
#       lambda_function_name = module.products_lambda.function_name
#       list_requires_auth   = false
#       read_requires_auth   = false
#       write_requires_auth  = true
#     }
#     "courses" = {
#       resource_path        = "courses"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.courses_lambda.invoke_arn
#       lambda_function_name = module.courses_lambda.function_name
#       list_requires_auth   = false
#       read_requires_auth   = false
#       write_requires_auth  = true
#     }
#     "contents" = {
#       resource_path        = "contents"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.contents_lambda.invoke_arn
#       lambda_function_name = module.contents_lambda.function_name
#       list_requires_auth   = false
#       read_requires_auth   = false
#       write_requires_auth  = true
#     }
#     "memberships" = {
#       resource_path        = "memberships"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.memberships_lambda.invoke_arn
#       lambda_function_name = module.memberships_lambda.function_name
#       list_requires_auth   = false
#       read_requires_auth   = false
#       write_requires_auth  = true
#     }
#     "coupons" = {
#       resource_path        = "coupons"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.coupons_lambda.invoke_arn
#       lambda_function_name = module.coupons_lambda.function_name
#       has_id_param         = true
#       list_requires_auth   = true
#       read_requires_auth   = false
#       write_requires_auth  = true
#     }
#     "storefront" = {
#       resource_path        = "storefront"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.storefront_lambda.invoke_arn
#       lambda_function_name = module.storefront_lambda.function_name
#       has_id_param         = true
#       list_requires_auth   = false
#       read_requires_auth   = false
#       write_requires_auth  = true
#     }
#   }
#
#   user_routes = {
#     "purchases" = {
#       path_part            = "purchases"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.user_lambda.invoke_arn
#       lambda_function_name = module.user_lambda.function_name
#     }
#     "memberships" = {
#       path_part            = "memberships"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.memberships_lambda.invoke_arn
#       lambda_function_name = module.memberships_lambda.function_name
#       has_id_param         = true
#     }
#     "access" = {
#       path_part            = "access"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.user_lambda.invoke_arn
#       lambda_function_name = module.user_lambda.function_name
#       has_nested_params    = true
#     }
#     "progress" = {
#       path_part            = "progress"
#       methods              = ["GET", "PUT"]
#       lambda_invoke_arn    = module.user_lambda.invoke_arn
#       lambda_function_name = module.user_lambda.function_name
#       has_id_param         = true
#     }
#   }
#
#   user_subresource_routes = {
#     "memberships-cancel" = {
#       parent_route_key     = "memberships"
#       path_part            = "cancel"
#       methods              = ["POST"]
#       lambda_invoke_arn    = module.user_lambda.invoke_arn
#       lambda_function_name = module.user_lambda.function_name
#     }
#   }
#
#   admin_routes = {
#     "applications" = {
#       path_part            = "applications"
#       methods              = ["GET", "POST", "PUT", "DELETE"]
#       lambda_invoke_arn    = module.applications_lambda.invoke_arn
#       lambda_function_name = module.applications_lambda.function_name
#       has_id_param         = true
#     }
#     "products" = {
#       path_part            = "products"
#       methods              = ["GET", "POST", "PUT", "DELETE"]
#       lambda_invoke_arn    = module.products_lambda.invoke_arn
#       lambda_function_name = module.products_lambda.function_name
#       has_id_param         = true
#     }
#     "courses" = {
#       path_part            = "courses"
#       methods              = ["GET", "POST", "PUT", "DELETE"]
#       lambda_invoke_arn    = module.courses_lambda.invoke_arn
#       lambda_function_name = module.courses_lambda.function_name
#       has_id_param         = true
#     }
#     "contents" = {
#       path_part            = "contents"
#       methods              = ["GET", "POST", "PUT", "DELETE"]
#       lambda_invoke_arn    = module.contents_lambda.invoke_arn
#       lambda_function_name = module.contents_lambda.function_name
#       has_id_param         = true
#     }
#     "memberships" = {
#       path_part            = "memberships"
#       methods              = ["GET", "POST", "PUT", "DELETE"]
#       lambda_invoke_arn    = module.memberships_lambda.invoke_arn
#       lambda_function_name = module.memberships_lambda.function_name
#       has_id_param         = true
#     }
#     "coupons" = {
#       path_part            = "coupons"
#       methods              = ["GET", "POST", "PUT", "DELETE"]
#       lambda_invoke_arn    = module.coupons_lambda.invoke_arn
#       lambda_function_name = module.coupons_lambda.function_name
#       has_id_param         = true
#     }
#     "purchases" = {
#       path_part            = "purchases"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.purchases_lambda.invoke_arn
#       lambda_function_name = module.purchases_lambda.function_name
#       has_id_param         = true
#     }
#     "uploads" = {
#       path_part            = "uploads"
#       methods              = ["GET", "POST", "PUT", "DELETE"]
#       lambda_invoke_arn    = module.uploads_lambda.invoke_arn
#       lambda_function_name = module.uploads_lambda.function_name
#       has_id_param         = true
#     }
#   }
#
#   subresource_routes = {
#     "contents-offerings" = {
#       parent_resource_key  = "contents"
#       path_part            = "offerings"
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.contents_lambda.invoke_arn
#       lambda_function_name = module.contents_lambda.function_name
#       requires_auth        = false
#     }
#   }
#
#   admin_nested_routes = {
#     "stripe-connect" = {
#       path_segments        = ["stripe", "connect"]
#       methods              = ["POST"]
#       lambda_invoke_arn    = module.stripe_connect_lambda.invoke_arn
#       lambda_function_name = module.stripe_connect_lambda.function_name
#     }
#     "stripe-connect-status" = {
#       path_segments        = ["stripe", "connect", "status"]
#       methods              = ["GET"]
#       lambda_invoke_arn    = module.stripe_connect_lambda.invoke_arn
#       lambda_function_name = module.stripe_connect_lambda.function_name
#     }
#   }
#
#   enable_cognito_auth   = true
#   cognito_user_pool_arn = module.cognito.user_pool_arn
#
#   tags = local.common_tags
# }

# REST API Gateway outputs (disabled)
# output "rest_api_endpoint" {
#   description = "REST API Gateway endpoint URL"
#   value       = module.api_gateway_rest.api_endpoint
# }
#
# output "rest_api_id" {
#   description = "REST API Gateway ID"
#   value       = module.api_gateway_rest.api_id
# }

