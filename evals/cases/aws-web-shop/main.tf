provider "aws" {
  region = "eu-west-1"
}

resource "aws_lb" "front" {
  name               = "shop-front"
  load_balancer_type = "application"
}

resource "aws_ecs_service" "shop" {
  name          = "shop"
  desired_count = 3
  depends_on    = [aws_lb.front]
}

resource "aws_lambda_function" "receipt" {
  function_name = "receipt"
  role          = var.receipt_role_arn
  environment {
    variables = {
      BUCKET = aws_s3_bucket.receipts.bucket
      DB     = aws_db_instance.orders.address
    }
  }
}
